"""Tree-sitter bound closed scalar source profiles, not a type checker.

The closed profiles include bounded Kotlin, C#, PHP, Rust and Lua object subsets.
Unsupported syntax fails closed; language runtimes, external linkage and
dependency artifacts remain unverified.
"""
import hashlib
import json
import re
import secrets
import subprocess
import sys
from pathlib import Path
from .codec import fail
from .numeric_lower_v02 import signed_i64_to_bigint, bigint_to_signed_width
from .bitwise_lower_v02 import bit_not, bit_binary, bit_shift, masked_shift_count, bigint_bit_binary, bigint_shift_dynamic
from .schema_v02 import validate
from .lower_cfg_v02 import lower_cfg
from .lua_string_v02 import lua_short_string
from .php_string_v02 import php_quoted_string
from .kotlin_string_v02 import kotlin_quoted_string
from .csharp_string_v02 import csharp_quoted_string

_PROFILES={'csharp':{'int':'i32','long':'i64','bool':'bool','string':'text'},'kotlin':{'Int':'i32','Long':'i64','Boolean':'bool','String':'text'},'rust':{'i32':'i32','i64':'i64','u8':'u8','u16':'u16','u32':'u32','u64':'u64','bool':'bool'},'php':{'int':'i64','bool':'bool','string':'bytes'},'lua':{}}


def import_syntax(source,*,language,entry_name=None,signature=None,program_id=None,timeout=20,project_handles=False,nominal_namespace=None,rust_usize_bits=None):
    if language not in _PROFILES: fail('UNSUPPORTED_FEATURE','source language')
    if type(project_handles) is not bool or project_handles and language!='rust': fail('INVALID_FORMAT','source object entry mode')
    if nominal_namespace is not None and (language!='rust' or not isinstance(nominal_namespace,str) or not re.fullmatch(r'[0-9a-f]{64}',nominal_namespace)): fail('INVALID_FORMAT','source nominal namespace')
    if rust_usize_bits is not None and (language!='rust' or type(rust_usize_bits) is not int or rust_usize_bits not in (32,64)): fail('INVALID_FORMAT','Rust usize target width')
    if not isinstance(source,str): fail('INVALID_FORMAT','source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    helper=Path(__file__).parent/'tree_sitter'/'parse.py';dependencies=Path(__file__).resolve().parent.parent/'.agent-local'/'tree-sitter'
    if not dependencies.is_dir(): fail('UNSUPPORTED_FEATURE','Tree-sitter dependencies unavailable')
    request=json.dumps({'language':language,'source':source},ensure_ascii=False,separators=(',',':')).encode('utf-8')
    try: result=subprocess.run([sys.executable,'-I',str(helper)],input=request,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','source parser deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','source parser unavailable')
    if result.returncode: fail('UNSUPPORTED_FEATURE','source parser or grammar')
    if len(result.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','source AST size')
    try: root=json.loads(result.stdout)
    except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','source AST')
    def children(n): return [x['node'] for x in n['children']]
    def field(n,name):
        values=[x['node'] for x in n['children'] if x['field']==name]
        if len(values)!=1: fail('UNSUPPORTED_FEATURE','source AST field')
        return values[0]
    def text(n):
        try: return raw[n['start']:n['end']].decode('utf-8')
        except (UnicodeError,KeyError,TypeError): fail('INVALID_FORMAT','source AST range')
    class_specs={};method_owners={};constructor_nodes={};php_constructors={};rust_methods={};rust_copy_classes=set();rust_clone_classes=set()
    def check_type(node):
        name=text(node)
        if language=='rust' and name=='usize': return 'rustusize'
        if language=='rust' and node['type']=='array_type':
            element=field(node,'element');length=field(node,'length');kind=_PROFILES['rust'].get(text(element));raw_length=text(length)
            if kind not in ('i32','i64','bool') or length['type']!='integer_literal' or not re.fullmatch(r'(?:0|[1-9][0-9]*)',raw_length) or int(raw_length)>1000000: fail('UNSUPPORTED_FEATURE','Rust array type')
            if rust_usize_bits is None and int(raw_length)>65535: fail('UNSUPPORTED_FEATURE','Rust array target width unspecified')
            return 'rustarray:'+kind+':'+raw_length
        if language=='rust' and node['type']=='reference_type':
            inner=field(node,'type');name=text(inner);prefix=raw[node['start']:inner['start']].decode('utf-8')
            if name not in class_specs or prefix not in ('&','&mut '): fail('UNSUPPORTED_FEATURE','Rust reference type')
            return ('borrow_mut:' if prefix=='&mut ' else 'borrow:')+name
        kind=('class:'+name if name in class_specs else _PROFILES[language].get(name))
        if kind is None: fail('UNSUPPORTED_FEATURE','source primitive type')
        return kind
    units=children(root)
    if language=='kotlin':
        functions_only=[];class_nodes=[node for node in units if node['type']=='class_declaration']
        if len(class_nodes)>100: fail('RESOURCE_LIMIT','Kotlin class count')
        for node in class_nodes:
            parts=children(node);name=text(field(node,'name'))
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name) or name in class_specs or any(part['type'] not in ('identifier','primary_constructor','class_body') for part in parts): fail('UNSUPPORTED_FEATURE','Kotlin class form')
            constructors=[part for part in parts if part['type']=='primary_constructor'];bodies=[part for part in parts if part['type']=='class_body']
            if len(constructors)!=1 or len(bodies)>1 or len(children(constructors[0]))!=1 or children(constructors[0])[0]['type']!='class_parameters': fail('UNSUPPORTED_FEATURE','Kotlin primary constructor')
            fields=[]
            for param in children(children(constructors[0])[0]):
                bits=children(param)
                if param['type']!='class_parameter' or len(bits)!=2 or [bit['type'] for bit in bits]!=['identifier','user_type']: fail('UNSUPPORTED_FEATURE','Kotlin class parameter')
                field_name=text(bits[0]);type_name=text(bits[1]);kind=_PROFILES['kotlin'].get(type_name)
                prefix=raw[param['start']:bits[0]['start']].decode('utf-8').strip()
                if prefix not in ('val','var') or kind is None or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',field_name) or any(item[0]==field_name for item in fields) or not re.fullmatch(prefix+r'\s+'+re.escape(field_name)+r'\s*:\s*'+re.escape(type_name),text(param)): fail('UNSUPPORTED_FEATURE','Kotlin class field')
                fields.append((field_name,kind,prefix=='var'))
            if len(fields)>100: fail('RESOURCE_LIMIT','Kotlin class field count')
            class_specs[name]=fields
            if bodies:
                for method in children(bodies[0]):
                    if method['type']!='function_declaration': fail('UNSUPPORTED_FEATURE','Kotlin class member')
                    method_owners[id(method)]=name;functions_only.append(method)
        units=[node for node in units if node['type']!='class_declaration']+functions_only
    if language=='rust':
        result=[];pending_derive=False;impls=[];struct_records=[];struct_names=set()
        for node in units:
            if node['type']=='attribute_item':
                if pending_derive: fail('UNSUPPORTED_FEATURE','Rust struct derive')
                if re.fullmatch(r'#\[\s*derive\s*\(\s*(?:Copy\s*,\s*Clone|Clone\s*,\s*Copy)\s*\)\s*\]',text(node)): pending_derive='copy'
                elif re.fullmatch(r'#\[\s*derive\s*\(\s*Clone\s*\)\s*\]',text(node)): pending_derive='clone'
                else: fail('UNSUPPORTED_FEATURE','Rust struct derive')
                continue
            if node['type']=='struct_item':
                name=text(field(node,'name'));parts=children(node)
                if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name) or name in struct_names or [x['type'] for x in parts]!=['type_identifier','field_declaration_list']: fail('UNSUPPORTED_FEATURE','Rust struct form')
                fields=[]
                for item in children(field(node,'body')):
                    if item['type']!='field_declaration' or len(children(item))!=2: fail('UNSUPPORTED_FEATURE','Rust struct field')
                    field_name=text(field(item,'name'));field_type=text(field(item,'type'))
                    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',field_name) or any(x[0]==field_name for x in fields): fail('UNSUPPORTED_FEATURE','Rust struct field name')
                    fields.append((field_name,field_type))
                if len(fields)>100: fail('RESOURCE_LIMIT','Rust struct field count')
                struct_names.add(name);struct_records.append((name,fields,pending_derive));pending_derive=False;continue
            if pending_derive: fail('UNSUPPORTED_FEATURE','Rust derive target')
            if node['type']=='impl_item': impls.append(node)
            else: result.append(node)
        if pending_derive or len(struct_records)>100: fail('RESOURCE_LIMIT','Rust struct count')
        remaining=list(struct_records)
        while remaining:
            progress=False
            for name,fields,copyable in list(remaining):
                if any(field_type in ('u8','u16','u32','u64') or field_type not in _PROFILES['rust'] and field_type not in struct_names for _,field_type in fields): fail('UNSUPPORTED_FEATURE','Rust struct field type')
                if any(field_type in struct_names and field_type not in class_specs for _,field_type in fields): continue
                if any(field_type in struct_names and field_type not in rust_copy_classes for _,field_type in fields): fail('UNSUPPORTED_FEATURE','Rust nested non-Copy field')
                class_specs[name]=[(field_name,_PROFILES['rust'].get(field_type,'class:'+field_type),True) for field_name,field_type in fields]
                if copyable=='copy': rust_copy_classes.add(name)
                if copyable in ('copy','clone'): rust_clone_classes.add(name)
                remaining.remove((name,fields,copyable));progress=True
            if not progress: fail('UNSUPPORTED_FEATURE','Rust recursive value struct')
        for node in impls:
            owner=text(field(node,'type'))
            if owner not in class_specs or len(children(node))!=2: fail('UNSUPPORTED_FEATURE','Rust impl form')
            for method in children(field(node,'body')):
                if method['type']!='function_item': fail('UNSUPPORTED_FEATURE','Rust impl member')
                params=children(field(method,'parameters'))
                if not params or params[0]['type']!='self_parameter' or text(params[0]) not in ('&self','&mut self'): fail('UNSUPPORTED_FEATURE','Rust method receiver')
                method_owners[id(method)]=owner;rust_methods[id(method)]=text(params[0])=='&mut self';result.append(method)
        units=result
        noncopy=set(class_specs)-rust_copy_classes
        if noncopy:
            for function in units:
                pending=[function];owned_names=set();ambiguous=False;inferred_local=False
                while pending:
                    item=pending.pop();pending.extend(children(item))
                    if item['type'] in ('parameter','let_declaration'):
                        types=[part['node'] for part in item['children'] if part['field']=='type']
                        names=[part['node'] for part in item['children'] if part['field']=='pattern']
                        owned=len(types)==1 and types[0]['type']=='type_identifier' and text(types[0]) in noncopy
                        if item['type']=='let_declaration' and not types:
                            values=[part['node'] for part in item['children'] if part['field']=='value']
                            if len(values)==1 and values[0]['type']=='struct_expression':
                                candidate=field(values[0],'name');owned=candidate['type']=='type_identifier' and text(candidate) in noncopy
                                if candidate['type']!='type_identifier' or text(candidate) not in class_specs: inferred_local=True
                            elif len(values)!=1 or values[0]['type'] not in ('integer_literal','boolean_literal'): inferred_local=True
                        if owned:
                            if len(names)!=1 or names[0]['type']!='identifier' or text(names[0]) in owned_names: ambiguous=True
                            else: owned_names.add(text(names[0]))
                pending=[(function,False,None,None,False)];has_control=False;unsafe_owned=ambiguous;uses={name:[] for name in owned_names}
                while pending:
                    item,in_reference,parent,parent_field,in_loop=pending.pop()
                    loop=in_loop or item['type'] in ('while_expression','loop_expression','for_expression')
                    pending.extend((part['node'],in_reference or item['type']=='reference_type',item['type'],part['field'],loop) for part in item['children'])
                    if item['type'] in ('if_expression','while_expression','loop_expression','for_expression','match_expression'): has_control=True
                    if item['type']=='type_identifier' and text(item) in noncopy and not in_reference and not (parent in ('parameter','let_declaration') and parent_field=='type' or parent=='struct_expression' and parent_field=='name' or parent=='function_item' and parent_field=='return_type'): unsafe_owned=True
                    if item['type']=='identifier' and text(item) in owned_names and not (parent in ('parameter','let_declaration') and parent_field=='pattern'):
                        move=not (parent in ('field_expression','reference_expression') and parent_field=='value');uses[text(item)].append((item['start'],move,in_loop))
                for references in uses.values():
                    for offset,move,in_loop in references:
                        if move and (in_loop or any(other>offset for other,_,_ in references)): unsafe_owned=True
                if has_control and (unsafe_owned or inferred_local): fail('UNSUPPORTED_FEATURE','Rust non-Copy control flow with ownership moves or inferred locals')
    if language=='csharp':
        if not units or any(node['type']!='class_declaration' for node in units): fail('UNSUPPORTED_FEATURE','C# class declarations')
        statics=[];instance_members=[];class_names=set()
        for cls in units:
            parts=children(cls);mods=[text(x) for x in parts if x['type']=='modifier'];name=text(field(cls,'name'))
            if len(mods)!=len(set(mods)) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name) or any(x['type'] not in ('modifier','identifier','declaration_list') for x in parts): fail('UNSUPPORTED_FEATURE','C# class form')
            if name in class_names: fail('CONFLICT','C# class identity')
            class_names.add(name)
            members=children(field(cls,'body'))
            if 'static' in mods:
                if set(mods)-{'static','public','internal'}: fail('UNSUPPORTED_FEATURE','C# static class modifiers')
                statics.append(members);continue
            if 'sealed' not in mods or set(mods)-{'sealed','public','internal'} or name in class_specs: fail('UNSUPPORTED_FEATURE','C# instance class modifiers')
            fields=[];constructor=None;methods=[]
            for member in members:
                if member['type']=='field_declaration':
                    bits=children(member);modifiers=[text(x) for x in bits if x['type']=='modifier'];declarations=[x for x in bits if x['type']=='variable_declaration']
                    if modifiers!=['public'] or len(declarations)!=1 or len(bits)!=2: fail('UNSUPPORTED_FEATURE','C# field declaration')
                    declaration=declarations[0];items=children(declaration);typename=text(field(declaration,'type'));kind=_PROFILES['csharp'].get(typename)
                    if kind is None or len(items)!=2 or items[1]['type']!='variable_declarator' or len(children(items[1]))!=1: fail('UNSUPPORTED_FEATURE','C# field type or initializer')
                    field_name=text(field(items[1],'name'))
                    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',field_name) or any(x[0]==field_name for x in fields): fail('UNSUPPORTED_FEATURE','C# field name')
                    fields.append((field_name,kind,True))
                elif member['type']=='constructor_declaration':
                    if constructor is not None or text(field(member,'name'))!=name: fail('UNSUPPORTED_FEATURE','C# constructor overload')
                    mods2=[text(x) for x in children(member) if x['type']=='modifier']
                    if mods2!=['public'] or any(x['type'] not in ('modifier','identifier','parameter_list','block') for x in children(member)): fail('UNSUPPORTED_FEATURE','C# constructor form')
                    constructor=member
                elif member['type']=='method_declaration': methods.append(member)
                else: fail('UNSUPPORTED_FEATURE','C# instance member')
            if any(field[0]==name for field in fields) or any(text(field(method,'name'))==name or any(item[0]==text(field(method,'name')) for item in fields) for method in methods): fail('UNSUPPORTED_FEATURE','C# member name collision')
            if constructor is None: fail('UNSUPPORTED_FEATURE','C# constructor required')
            if len(fields)>100: fail('RESOURCE_LIMIT','C# class field count')
            class_specs[name]=fields;constructor_nodes[id(constructor)]=name;method_owners[id(constructor)]=name;instance_members.append(constructor)
            for method in methods: method_owners[id(method)]=name;instance_members.append(method)
        if len(statics)!=1 or len(class_specs)>100: fail('UNSUPPORTED_FEATURE','C# entry static class')
        units=statics[0]+instance_members
    if language=='php':
        if not units or units[0]['type']!='php_tag' or text(units[0])!='<?php': fail('UNSUPPORTED_FEATURE','PHP source tag')
        units=units[1:]
    if language=='php':
        class_nodes=[node for node in units if node['type']=='class_declaration'];methods=[]
        if len(class_nodes)>100: fail('RESOURCE_LIMIT','PHP class count')
        for node in class_nodes:
            name=text(field(node,'name'));parts=children(node)
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name) or any(name.lower()==other.lower() for other in class_specs) or [x['type'] for x in parts]!=['final_modifier','name','declaration_list']: fail('UNSUPPORTED_FEATURE','PHP class form')
            fields=[];constructor=None;local_methods=[]
            for member in children(field(node,'body')):
                bits=children(member)
                if member['type']=='property_declaration':
                    if len(bits)!=3 or bits[0]['type']!='visibility_modifier' or text(bits[0])!='public' or bits[2]['type']!='property_element' or len(children(bits[2]))!=1: fail('UNSUPPORTED_FEATURE','PHP typed property')
                    kind=_PROFILES['php'].get(text(field(member,'type')));field_name=text(field(bits[2],'name'))
                    if kind is None or not re.fullmatch(r'\$[A-Za-z_][A-Za-z0-9_]*',field_name) or any(x[0]==field_name[1:] for x in fields): fail('UNSUPPORTED_FEATURE','PHP property type')
                    fields.append((field_name[1:],kind,True))
                elif member['type']=='method_declaration':
                    name_node=field(member,'name');method_name=text(name_node)
                    if method_name.lower()=='__construct':
                        if constructor is not None: fail('CONFLICT','PHP constructor')
                        constructor=member
                    elif method_name.startswith('__'): fail('UNSUPPORTED_FEATURE','PHP magic method')
                    else: local_methods.append(member)
                else: fail('UNSUPPORTED_FEATURE','PHP class member')
            if constructor is None or len(fields)>100: fail('UNSUPPORTED_FEATURE','PHP constructor required')
            mods=[text(part) for part in children(constructor) if part['type']=='visibility_modifier']
            if mods!=['public'] or any(part['type'] not in ('visibility_modifier','name','formal_parameters','compound_statement') for part in children(constructor)): fail('UNSUPPORTED_FEATURE','PHP constructor form')
            params=[]
            for param in children(field(constructor,'parameters')):
                if param['type']!='simple_parameter': fail('UNSUPPORTED_FEATURE','PHP constructor parameter')
                ptype=field(param,'type');pname=field(param,'name');kind=_PROFILES['php'].get(text(ptype));var=text(pname)
                if kind is None or not re.fullmatch(re.escape(text(ptype))+r'\s+\$[A-Za-z_][A-Za-z0-9_]*',text(param)) or any(p[0]==var for p in params): fail('UNSUPPORTED_FEATURE','PHP constructor parameter')
                params.append((var,kind))
            writes={}
            for statement in children(field(constructor,'body')):
                parts2=children(statement)
                if statement['type']!='expression_statement' or len(parts2)!=1 or parts2[0]['type']!='assignment_expression': fail('UNSUPPORTED_FEATURE','PHP constructor assignment')
                left=field(parts2[0],'left');right=field(parts2[0],'right')
                if left['type']!='member_access_expression' or text(field(left,'object'))!='$this' or raw[left['end']:right['start']].decode('utf-8').strip()!='=': fail('UNSUPPORTED_FEATURE','PHP constructor field')
                field_name=text(field(left,'name'));var=text(right);matches=[t for n,t in params if n==var];expected=[t for n,t,_ in fields if n==field_name]
                if right['type']!='variable_name' or len(matches)!=1 or matches!=expected or field_name in writes: fail('UNSUPPORTED_FEATURE','PHP constructor binding')
                writes[field_name]=var
            if set(writes)!={field[0] for field in fields}: fail('UNSUPPORTED_FEATURE','PHP uninitialized property')
            class_specs[name]=fields;php_constructors[name]=(params,writes)
            for method in local_methods: method_owners[id(method)]=name;methods.append(method)
        units=[node for node in units if node['type']!='class_declaration']+methods
    expected={'csharp':'method_declaration','kotlin':'function_declaration','rust':'function_item','php':'function_definition','lua':'function_declaration'}[language]
    if not units or len(units)>1000 or any(n['type']!=expected and id(n) not in constructor_nodes and not (language=='php' and id(n) in method_owners) for n in units): fail('UNSUPPORTED_FEATURE','source top-level functions')
    if language=='lua':
        if not isinstance(signature,dict) or set(signature) not in ({'params','returns'},{'params','returns','helpers'}): fail('INVALID_FORMAT','Lua signature')
        def read_signature(value):
            if not isinstance(value,dict) or set(value)!={'params','returns'} or not isinstance(value['params'],list) or any(x not in ('i64','bool','bytes') for x in value['params']) or value['returns'] not in ('i64','bool','bytes'): fail('INVALID_FORMAT','Lua signature')
            return value['params'],value['returns']
        main_sig=read_signature({'params':signature['params'],'returns':signature['returns']});helpers=signature.get('helpers',{})
        if not isinstance(helpers,dict): fail('INVALID_FORMAT','Lua helper signatures')
    elif signature is not None: fail('INVALID_FORMAT','unexpected source signature')
    records=[];names=set()
    for node in units:
        name_node=field(node,'name');name=text(name_node)
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name): fail('UNSUPPORTED_FEATURE','source function name')
        owner=method_owners.get(id(node));is_constructor=id(node) in constructor_nodes;key=(owner+'.@constructor' if is_constructor else owner+'.'+(name.lower() if language=='php' else name)) if owner else name.lower() if language=='php' else name
        if key in names: fail('INVALID_PROGRAM','duplicate source function')
        names.add(key)
        if language=='csharp':
            mods=[text(x) for x in children(node) if x['type']=='modifier']
            if owner:
                if mods!=['public']: fail('UNSUPPORTED_FEATURE','C# instance method visibility')
            elif 'static' not in mods or any(x not in ('static','public','private','internal') for x in mods): fail('UNSUPPORTED_FEATURE','C# method modifiers')
            if any(x['type'] not in ('modifier','predefined_type','identifier','parameter_list','block') for x in children(node)): fail('UNSUPPORTED_FEATURE','C# method form')
            parameters=field(node,'parameters');return_kind='unit' if is_constructor else check_type(field(node,'returns'));body=field(node,'body')
        elif language=='kotlin':
            parts=children(node)
            if len(parts)!=4 or [x['type'] for x in parts]!=['identifier','function_value_parameters','user_type','function_body']: fail('UNSUPPORTED_FEATURE','Kotlin function form')
            parameters=parts[1];return_kind=check_type(parts[2]);body=parts[3]
        elif language=='rust':
            if any(x['type'] not in ('visibility_modifier','identifier','parameters','primitive_type','type_identifier','array_type','unit_type','block') for x in children(node)): fail('UNSUPPORTED_FEATURE','Rust function form')
            if any(text(x)!='pub' for x in children(node) if x['type']=='visibility_modifier'): fail('UNSUPPORTED_FEATURE','Rust visibility')
            parameters=field(node,'parameters');return_nodes=[part['node'] for part in node['children'] if part['field']=='return_type']
            if len(return_nodes)>1: fail('UNSUPPORTED_FEATURE','Rust return type')
            return_kind='rustunit' if not return_nodes or return_nodes[0]['type']=='unit_type' and text(return_nodes[0])=='()' else check_type(return_nodes[0]);body=field(node,'body')
        elif language=='php':
            prefix=raw[node['start']:name_node['start']].decode('utf-8')
            if not re.fullmatch(r'public\s+function\s+' if owner else r'function\s+',prefix): fail('UNSUPPORTED_FEATURE','PHP function form')
            if any(x['type'] not in ('visibility_modifier','name','formal_parameters','primitive_type','compound_statement') for x in children(node)): fail('UNSUPPORTED_FEATURE','PHP function form')
            parameters=field(node,'parameters');return_kind=check_type(field(node,'return_type'));body=field(node,'body')
        else:
            if any(x['type'] not in ('identifier','parameters','block') for x in children(node)): fail('UNSUPPORTED_FEATURE','Lua function form')
            parameters=field(node,'parameters');return_kind=None;body=field(node,'body')
        params=[];parameter_mutability={}
        for param in children(parameters):
            if language=='rust' and owner and param['type']=='self_parameter': continue
            if language=='lua':
                if param['type']!='identifier': fail('UNSUPPORTED_FEATURE','Lua parameter')
                var=text(param);kind=None
            elif language=='kotlin':
                parts=children(param)
                if param['type']!='parameter' or len(parts)!=2 or [x['type'] for x in parts]!=['identifier','user_type']: fail('UNSUPPORTED_FEATURE','Kotlin parameter')
                var=text(parts[0]);kind=check_type(parts[1])
                if not re.fullmatch(re.escape(var)+r'[ \t]*:[ \t]*'+re.escape(text(parts[1])),text(param)): fail('UNSUPPORTED_FEATURE','Kotlin parameter modifiers')
            else:
                if param['type'] not in ('parameter','simple_parameter'): fail('UNSUPPORTED_FEATURE','source parameter')
                var=text(field(param,'pattern' if language=='rust' else 'name'));type_node=field(param,'type');kind=check_type(type_node)
                if language=='rust' and kind=='rustusize': fail('UNSUPPORTED_FEATURE','Rust usize parameter domain')
                if language=='php':
                    if not re.fullmatch(re.escape(text(type_node))+r'[ \t]+\$[A-Za-z_][A-Za-z0-9_]*',text(param)): fail('UNSUPPORTED_FEATURE','PHP parameter form')
                elif language=='rust':
                    if not re.fullmatch(r'(?:mut[ \t]+)?'+re.escape(var)+r'[ \t]*:[ \t]*'+re.escape(text(type_node)),text(param)): fail('UNSUPPORTED_FEATURE','Rust parameter form')
                    parameter_mutability[var]=bool(re.match(r'mut[ \t]+',text(param)))
                else:
                    if not re.fullmatch(re.escape(text(type_node))+r'[ \t]+'+re.escape(var),text(param)): fail('UNSUPPORTED_FEATURE','C# parameter form')
            if not re.fullmatch(r'\$?[A-Za-z_][A-Za-z0-9_]*',var): fail('UNSUPPORTED_FEATURE','source parameter name')
            params.append((var,kind))
        if len(params)>64 or len({x for x,_ in params})!=len(params): fail('INVALID_PROGRAM','source parameters')
        if owner: params.insert(0,('@this',(('borrow_mut:' if rust_methods[id(node)] else 'borrow:') if language=='rust' else 'class:')+owner))
        records.append({'name':name,'key':key,'owner':owner,'constructor':is_constructor,'receiverMutable':rust_methods.get(id(node),False),'parameterMutable':parameter_mutability,'params':params,'returns':return_kind,'body':body})
    if any(record['owner'] is None and record['name'] in class_specs for record in records): fail('UNSUPPORTED_FEATURE','source constructor name collision')
    if entry_name is None:
        if len(records)!=1: fail('UNSUPPORTED_FEATURE','source entry selection')
        entry_name=records[0]['name']
    selected=[x for x in records if x['owner'] is None and x['key']==(entry_name.lower() if language=='php' and isinstance(entry_name,str) else entry_name)]
    if len(selected)!=1: fail('UNRESOLVED_BINDING','source entry')
    if any(t and t.startswith(('borrow:','borrow_mut:')) for _,t in selected[0]['params']): fail('UNSUPPORTED_FEATURE','Rust reference entry ABI')
    if language=='rust' and any(t and t.startswith('class:') and t[6:] not in rust_copy_classes for t in [*(t for _,t in selected[0]['params']),selected[0]['returns']]): fail('UNSUPPORTED_FEATURE','Rust non-Copy entry ABI')
    if language=='rust' and not project_handles and any(t and t.startswith('rustarray:') for t in [*(t for _,t in selected[0]['params']),selected[0]['returns']]): fail('UNSUPPORTED_FEATURE','Rust array entry requires project handles')
    if not project_handles and (any(t and t.startswith('class:') for _,t in selected[0]['params']) or selected[0]['returns'] and selected[0]['returns'].startswith('class:')): fail('UNSUPPORTED_FEATURE','source object entry ABI')
    if language=='lua':
        if set(helpers)!={x['name'] for x in records if x is not selected[0]}: fail('UNRESOLVED_BINDING','Lua helper signatures')
        for record in records:
            kinds,ret=main_sig if record is selected[0] else read_signature(helpers[record['name']])
            if len(kinds)!=len(record['params']): fail('INVALID_PROGRAM','Lua signature arity')
            record['params']=[(name,t) for (name,_),t in zip(record['params'],kinds)];record['returns']=ret
    issued=set()
    def ident():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in issued: issued.add(value);return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident()
    def class_id(name):
        if nominal_namespace is None: return ident()
        value=hashlib.sha256(('rust-class\0'+nominal_namespace+'\0'+hashlib.sha256(raw).hexdigest()+'\0'+name).encode('utf-8')).hexdigest()[:32]
        if value=='0'*32 or value in issued: fail('CONFLICT','Rust nominal identity collision')
        issued.add(value);return value
    class_ids={name:class_id(name) for name in class_specs};mutable_refs=set();moved_refs=set();move_wrappers={};move_definitions=[];text_wrappers={}
    def descriptor(kind):
        if kind in ('u8','u16','u32','u64'): return {'kind':'bigint'}
        if kind=='luakey': return {'kind':'dynamic'}
        if kind=='rustunit': return {'kind':'unit'}
        if kind=='rustusize': return {'kind':'i64'}
        if kind.startswith('rustborrowval:'): return {'kind':kind.split(':',1)[1]}
        if kind.startswith('rustmutborrow:'): return {'kind':'i32'}
        if kind.startswith('rustarray:'): return {'kind':'array','element':{'kind':kind.split(':')[1]},'nullable':False}
        return {'kind':'ref','nominal':class_ids[kind.split(':',1)[1]],'nullable':False} if kind.startswith(('class:','borrow:','borrow_mut:')) else {'kind':'dict','element':{'kind':'dynamic'},'nullable':False} if kind=='luatable' else {'kind':'text','nullable':language=='csharp'} if kind=='text' else {'kind':kind}
    def unsigned_normalize(region,value,kind):
        modulus=ident();result=ident();region.extend([{'op':'const','id':modulus,'type':{'kind':'bigint'},'value':str(1 << int(kind[1:]))},{'op':'mod','id':result,'left':value,'right':modulus}]);return result
    def rust_nominal(kind):
        return kind.split(':',1)[1] if kind.startswith(('class:','borrow:','borrow_mut:')) else None
    functions={r['key']:(ident(),[t for _,t in r['params']],r['returns']) for r in records}
    rust_mutable_methods={r['key']:r['receiverMutable'] for r in records if r['owner'] and language=='rust'}
    default='i64' if language in ('php','lua') else 'i32'
    def kotlin_to_text(value,kind,region):
        if kind=='text': return value
        if kind in ('i32','i64'):
            if kind=='i32': widened=ident();region.append({'op':'i32ToI64','id':widened,'value':value});value=widened
            from .numeric_lower_v02 import signed_i64_text
            return signed_i64_text(region,ident,value)
        if kind=='bool':
            entry=ident();yes=ident();no=ident();positive=ident();negative=ident();out=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':value,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'text','id':positive,'units':[116,114,117,101]}],'term':{'kind':'yield','value':positive}},{'id':no,'params':[],'body':[{'op':'text','id':negative,'units':[102,97,108,115,101]}],'term':{'kind':'yield','value':negative}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'text','nullable':False},'entry':entry,'args':[],'blocks':blocks});return out
        fail('UNSUPPORTED_FEATURE','Kotlin string conversion')
    def csharp_nullable_text(value,region):
        if 'nullable' not in text_wrappers:
            wrapper=ident();argument=ident();text_wrappers['nullable']=wrapper;typ={'kind':'text','nullable':True}
            move_definitions.append({'op':'function','id':wrapper,'params':[{'id':argument,'type':typ}],'returns':typ,'body':[{'op':'return','value':argument}]})
        out=ident();region.append({'op':'call','id':out,'callee':text_wrappers['nullable'],'args':[value]});return out
    def source_convert(value,actual,expected,region):
        if actual==expected: return value
        if language=='csharp' and (actual,expected)==('i32','i64'):
            result=ident();region.append({'op':'i32ToI64','id':result,'value':value});return result
        fail('UNSUPPORTED_FEATURE','source implicit conversion')
    def lua_tostring(value,kind,region):
        if kind=='bytes': return value
        if kind=='i64':
            from .numeric_lower_v02 import signed_i64_bytes
            return signed_i64_bytes(region,ident,value)
        if kind=='bool':
            entry=ident();yes=ident();no=ident();positive=ident();negative=ident();out=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':value,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'bytes','id':positive,'units':[116,114,117,101]}],'term':{'kind':'yield','value':positive}},{'id':no,'params':[],'body':[{'op':'bytes','id':negative,'units':[102,97,108,115,101]}],'term':{'kind':'yield','value':negative}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bytes'},'entry':entry,'args':[],'blocks':blocks});return out
        fail('UNSUPPORTED_FEATURE','Lua tostring value type')
    def lua_type(value,kind,region):
        if kind=='luakey': kind='dynamic'
        labels={'bool':'boolean','i64':'number','bytes':'string','luatable':'table','nil':'nil'}
        if kind!='dynamic':
            if kind not in labels: fail('UNSUPPORTED_FEATURE','Lua type value')
            out=ident();region.append({'op':'bytes','id':out,'units':[ord(ch) for ch in labels[kind]]});return out
        entry=ident();current=entry;blocks=[]
        for tag in ('bool','i64','bytes','luatable','nil'):
            typ={'kind':'text','nullable':True} if tag=='nil' else descriptor(tag)
            test=ident();yes=ident();next_block=ident();result=ident()
            blocks.append({'id':current,'params':[],'body':[{'op':'dynamicIs','id':test,'value':value,'type':typ}],'term':{'kind':'branch','condition':test,'trueTarget':yes,'trueArgs':[],'falseTarget':next_block,'falseArgs':[]}})
            blocks.append({'id':yes,'params':[],'body':[{'op':'bytes','id':result,'units':[ord(ch) for ch in labels[tag]]}],'term':{'kind':'yield','value':result}});current=next_block
        fallback=ident();blocks.append({'id':current,'params':[],'body':[{'op':'bytes','id':fallback,'units':[]},{'op':'throw','type':'lua.Error'}],'term':{'kind':'yield','value':fallback}})
        out=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bytes'},'entry':entry,'args':[],'blocks':blocks});return out
    def lua_equal(left,lt,right,rt,region):
        if lt=='luakey': lt='dynamic'
        if rt=='luakey': rt='dynamic'
        if lt not in ('dynamic','bool','i64','bytes','luatable') or rt not in ('dynamic','bool','i64','bytes','luatable'): fail('UNSUPPORTED_FEATURE','Lua equality value type')
        if lt!='dynamic': boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':left});left=boxed
        if rt!='dynamic': boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':right});right=boxed
        entry=ident();current=entry;blocks=[]
        for kind in ('bool','i64','bytes','luatable','nil'):
            t={'kind':'text','nullable':True} if kind=='nil' else descriptor(kind)
            left_test,right_test,check_right,compare,next_block=(ident() for _ in range(5))
            blocks.append({'id':current,'params':[],'body':[{'op':'dynamicIs','id':left_test,'value':left,'type':t}],'term':{'kind':'branch','condition':left_test,'trueTarget':check_right,'trueArgs':[],'falseTarget':next_block,'falseArgs':[]}})
            fail_block=ident();false=ident()
            blocks.append({'id':check_right,'params':[],'body':[{'op':'dynamicIs','id':right_test,'value':right,'type':t}],'term':{'kind':'branch','condition':right_test,'trueTarget':compare,'trueArgs':[],'falseTarget':fail_block,'falseArgs':[]}})
            blocks.append({'id':fail_block,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}})
            if kind=='nil':
                result=ident();body=[{'op':'const','id':result,'type':{'kind':'bool'},'value':True}]
            else:
                a,b,result=ident(),ident(),ident();body=[{'op':'dynamicUnbox','id':a,'value':left,'type':t},{'op':'dynamicUnbox','id':b,'value':right,'type':t},{'op':'eq','id':result,'left':a,'right':b}]
            blocks.append({'id':compare,'params':[],'body':body,'term':{'kind':'yield','value':result}});current=next_block
        false=ident();blocks.append({'id':current,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}})
        out=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out
    def lua_truth(value,kind,region):
        if kind=='luakey': kind='dynamic'
        if kind=='bool': return value
        if kind!='dynamic':
            out=ident();region.append({'op':'const','id':out,'type':{'kind':'bool'},'value':True});return out
        is_bool=ident();is_nil=ident();unboxed=ident();truth=ident();entry=ident();yes=ident();no=ident();out=ident()
        region.append({'op':'dynamicIs','id':is_bool,'value':value,'type':{'kind':'bool'}})
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_bool,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'dynamicUnbox','id':unboxed,'value':value,'type':{'kind':'bool'}}],'term':{'kind':'yield','value':unboxed}},{'id':no,'params':[],'body':[{'op':'dynamicIs','id':is_nil,'value':value,'type':{'kind':'text','nullable':True}},{'op':'not','id':truth,'value':is_nil}],'term':{'kind':'yield','value':truth}}]
        blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out
    def lua_index(node):
        target=field(node,'table');member=field(node,'field')
        if node['type']=='dot_index_expression':
            if member['type']!='identifier' or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',text(member)) or raw[target['end']:member['start']].decode('utf-8')!='.': fail('UNSUPPORTED_FEATURE','Lua table field')
            return target,text(member).encode('utf-8').decode('latin-1')
        if node['type']=='bracket_index_expression' and member['type']=='string':
            return target,lua_short_string(text(member)).decode('latin-1')
        if node['type']=='bracket_index_expression': return target,member
        fail('UNSUPPORTED_FEATURE','Lua table key')
    def lua_table_receiver(value,kind,region):
        if kind=='dynamic':
            out=ident();region.append({'op':'dynamicUnbox','id':out,'value':value,'type':descriptor('luatable')});return out
        if kind!='luatable': fail('UNSUPPORTED_FEATURE','Lua table receiver')
        return value
    def lua_integer_key(value,region):
        from .numeric_lower_v02 import signed_i64_decimal
        number=signed_i64_decimal(region,ident,value);prefix=ident();out=ident();region.extend([{'op':'unicode','id':prefix,'points':[105,58]},{'op':'unicodeConcat','id':out,'left':prefix,'right':number}]);return out
    def lua_encode_key(value,kind,region):
        if kind=='i64': return lua_integer_key(value,region)
        if kind=='bytes':
            converted=ident();prefix=ident();out=ident();region.extend([{'op':'bytesToUnicode','id':converted,'text':value},{'op':'unicode','id':prefix,'points':[115,58]},{'op':'unicodeConcat','id':out,'left':prefix,'right':converted}]);return out
        if kind=='bool':
            yes=ident();no=ident();entry=ident();true_value=ident();false_value=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':value,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'unicode','id':true_value,'points':[98,58,49]}],'term':{'kind':'yield','value':true_value}},{'id':no,'params':[],'body':[{'op':'unicode','id':false_value,'points':[98,58,48]}],'term':{'kind':'yield','value':false_value}}];blocks.sort(key=lambda block:block['id'])
            region.append({'op':'cfg','id':out,'type':{'kind':'unicode','nullable':False},'entry':entry,'args':[],'blocks':blocks});return out
        fail('UNSUPPORTED_FEATURE','Lua dynamic table key type')
    def lua_key(key,region,scope,depth=0):
        if isinstance(key,str):
            out=ident();original=ident();boxed=ident();region.extend([{'op':'unicode','id':out,'points':[ord(ch) for ch in 's:'+key]},{'op':'bytes','id':original,'units':[ord(ch) for ch in key]},{'op':'dynamicBox','id':boxed,'value':original}]);return out,boxed
        if key.get('type')=='nil':
            out=ident();null=ident();boxed=ident();region.extend([{'op':'unicode','id':out,'points':[110,58,110,105,108]},{'op':'const','id':null,'type':{'kind':'text','nullable':True},'value':None},{'op':'dynamicBox','id':boxed,'value':null}]);return out,boxed
        value,kind=expression(key,region,scope,depth+1)
        if kind=='luakey':
            entry=ident();current=entry;blocks=[]
            for tag in ('i64','bytes','bool'):
                test=ident();yes=ident();next_block=ident();unboxed=ident();branch=[{'op':'dynamicUnbox','id':unboxed,'value':value,'type':descriptor(tag)}]
                encoded=lua_encode_key(unboxed,tag,branch)
                blocks.append({'id':current,'params':[],'body':[{'op':'dynamicIs','id':test,'value':value,'type':descriptor(tag)}],'term':{'kind':'branch','condition':test,'trueTarget':yes,'trueArgs':[],'falseTarget':next_block,'falseArgs':[]}})
                blocks.append({'id':yes,'params':[],'body':branch,'term':{'kind':'yield','value':encoded}});current=next_block
            fallback=ident();blocks.append({'id':current,'params':[],'body':[{'op':'unicode','id':fallback,'points':[]},{'op':'throw','type':'lua.Error'}],'term':{'kind':'yield','value':fallback}})
            out=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'unicode','nullable':False},'entry':entry,'args':[],'blocks':blocks});return out,value
        if kind not in ('i64','bytes','bool'): fail('UNSUPPORTED_FEATURE','Lua dynamic table key type')
        boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});return lua_encode_key(value,kind,region),boxed
    def lua_table_store(obj,key,key_value,value,kind,region,*,raw=False):
        if not raw: obj,_=lua_follow(obj,key,'newindex',region)
        nil_key=ident();invalid=ident();region.extend([{'op':'unicode','id':nil_key,'points':[110,58,110,105,108]},{'op':'eq','id':invalid,'left':key,'right':nil_key},{'op':'if','condition':invalid,'then':[{'op':'throw','type':'lua.Error'}],'else':[]}])
        if kind!='dynamic':
            boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':value});value=boxed
        prefix=ident();key_meta=ident();is_nil=ident();exists=ident();region.extend([{'op':'unicode','id':prefix,'points':[107,58]},{'op':'unicodeConcat','id':key_meta,'left':prefix,'right':key},{'op':'dynamicIs','id':is_nil,'value':value,'type':{'kind':'text','nullable':True}}])
        region.append({'op':'if','condition':is_nil,'then':[{'op':'dictContains','id':exists,'dict':obj,'key':key},{'op':'if','condition':exists,'then':[{'op':'dictDelete','dict':obj,'key':key},{'op':'dictDelete','dict':obj,'key':key_meta}],'else':[]}],'else':[{'op':'dictSet','dict':obj,'key':key_meta,'value':key_value},{'op':'dictSet','dict':obj,'key':key,'value':value}]})
    def lua_follow(receiver,key,operation,region):
        # Ordinary keys are encoded with s:/i:/b: prefixes; this private key
        # represents an admitted table-valued metatable operation.
        meta=ident();zero=ident();one=ident();limit=ident();cursor=ident();count=ident();final=ident();final_count=ident();found=ident();has_meta=ident();entry=ident();yes=ident();no=ident();false=ident();test=ident();over=ident();boxed=ident();next_table=ident();next_count=ident()
        region.extend([{'op':'unicode','id':meta,'points':[ord(ch) for ch in 'm:'+operation]},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':limit,'type':{'kind':'i32'},'value':'2000'}])
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':found,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':has_meta}}];blocks.sort(key=lambda block:block['id'])
        condition=[{'op':'dictContains','id':found,'dict':cursor,'key':key},{'op':'dictContains','id':has_meta,'dict':cursor,'key':meta},{'op':'cfg','id':test,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks}]
        body=[{'op':'eq','id':over,'left':count,'right':limit},{'op':'if','condition':over,'then':[{'op':'throw','type':'lua.Error'}],'else':[]},{'op':'dictGet','id':boxed,'dict':cursor,'key':meta},{'op':'dynamicUnbox','id':next_table,'value':boxed,'type':descriptor('luatable')},{'op':'add','id':next_count,'left':count,'right':one}]
        region.append({'op':'loop','state':[{'id':cursor,'initial':receiver,'result':final},{'id':count,'initial':zero,'result':final_count}],'condition':condition,'test':test,'body':body,'next':[next_table,next_count]})
        present=ident();region.append({'op':'dictContains','id':present,'dict':final,'key':key});return final,present
    def lua_raw_value(receiver,key,present,region):
        value=ident();null=ident();nil=ident();entry=ident();yes=ident();no=ident();out=ident()
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':present,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'dictGet','id':value,'dict':receiver,'key':key}],'term':{'kind':'yield','value':value}},{'id':no,'params':[],'body':[{'op':'const','id':null,'type':{'kind':'text','nullable':True},'value':None},{'op':'dynamicBox','id':nil,'value':null}],'term':{'kind':'yield','value':nil}}]
        blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'dynamic'},'entry':entry,'args':[],'blocks':blocks});return out
    def lua_length(value,kind,region):
        if kind=='bytes':
            length=ident();out=ident();region.extend([{'op':'bytesLength','id':length,'text':value},{'op':'i32ToI64','id':out,'value':length}]);return out
        table=lua_table_receiver(value,kind,region);one=ident();cursor=ident();final=ident();test=ident();next_value=ident();out=ident();condition=[]
        region.append({'op':'const','id':one,'type':{'kind':'i64'},'value':'1'})
        key=lua_integer_key(cursor,condition);condition.append({'op':'dictContains','id':test,'dict':table,'key':key})
        region.append({'op':'loop','state':[{'id':cursor,'initial':one,'result':final}],'condition':condition,'test':test,'body':[{'op':'add','id':next_value,'left':cursor,'right':one}],'next':[next_value]})
        region.append({'op':'sub','id':out,'left':final,'right':one});return out
    def csharp_receiver(node,region,scope,depth=0):
        member=field(node,'name');receivers=[part['node'] for part in node['children'] if part['field']=='expression']
        if len(receivers)==1:
            target=receivers[0]
            if raw[target['end']:member['start']].decode('utf-8').strip()!='.': fail('UNSUPPORTED_FEATURE','C# member access')
            return expression(target,region,scope,depth+1),member
        if not receivers and re.fullmatch(r'this\s*\.\s*',raw[node['start']:member['start']].decode('utf-8')) and '@this' in scope: return scope['@this'],member
        fail('UNSUPPORTED_FEATURE','C# member receiver')
    def integer_literal(value,negative=False):
        suffix=''
        if language in ('kotlin','csharp') and value.endswith(('L','l')):
            if language=='kotlin' and value.endswith('l'): fail('UNSUPPORTED_FEATURE','Kotlin integer suffix')
            suffix='i64';value=value[:-1]
        elif language=='rust':
            match=re.fullmatch(r'((?:0|[1-9][0-9]*))_?(i32|i64|u8|u16|u32|u64)',value)
            if match: value,suffix=match.groups()
        kind=suffix or default;bits=int(kind[1:]) if kind.startswith('u') else 32 if kind=='i32' else 64
        if not re.fullmatch(r'(?:0|[1-9][0-9]*)',value) or len(value)>20: fail('UNSUPPORTED_FEATURE','source integer literal')
        number=int(value)
        if kind.startswith('u'):
            if negative or number>=1<<bits: fail('UNSUPPORTED_FEATURE','source integer range')
            return kind,number
        limit=1<<(bits-1)
        if number>=limit and not (negative and number==limit and (kind=='i32' or language=='rust' and suffix=='i64')): fail('UNSUPPORTED_FEATURE','source integer range')
        if negative and language in ('php','lua') and number==limit: fail('UNSUPPORTED_FEATURE','source integer range')
        return kind,-number if negative else number
    def rust_array_location(node,region,scope,depth=0):
        parts=children(node)
        if len(parts)!=2 or parts[0]['type']!='identifier': fail('UNSUPPORTED_FEATURE','Rust array index form')
        index_node=parts[1]
        while index_node['type']=='parenthesized_expression' and len(children(index_node))==1: index_node=children(index_node)[0]
        array,kind=expression(parts[0],region,scope,depth+1)
        if not kind.startswith('rustarray:'): fail('UNSUPPORTED_FEATURE','Rust array index target')
        _,element,length=kind.split(':')
        if index_node['type']=='integer_literal':
            match=re.fullmatch(r'(0|[1-9][0-9]*)(?:usize)?',text(index_node))
            if not match or int(match.group(1))>=int(length): fail('UNSUPPORTED_FEATURE','Rust constant array index')
            value=ident();region.append({'op':'const','id':value,'type':{'kind':'i32'},'value':match.group(1)});return array,value,element
        if index_node['type']=='type_cast_expression' and text(field(index_node,'type'))=='usize':
            if rust_usize_bits is None: fail('UNSUPPORTED_FEATURE','Rust usize target width unspecified')
            value,t=expression(field(index_node,'value'),region,scope,depth+1)
            if t!='i32': fail('UNSUPPORTED_FEATURE','Rust array index cast width')
            zero=ident();limit=ident();negative=ident();inside=ident();outside=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':limit,'type':{'kind':'i32'},'value':length},{'op':'lt','id':negative,'left':value,'right':zero},{'op':'lt','id':inside,'left':value,'right':limit},{'op':'not','id':outside,'value':inside},{'op':'if','condition':negative,'then':[{'op':'throw','type':'rust.Panic'}],'else':[]},{'op':'if','condition':outside,'then':[{'op':'throw','type':'rust.Panic'}],'else':[]}]);return array,value,element
        if index_node['type'] in ('identifier','call_expression'):
            value,t=expression(index_node,region,scope,depth+1)
            if t!='rustusize': fail('UNSUPPORTED_FEATURE','Rust array index type')
            limit=ident();inside=ident();outside=ident();narrowed=ident();region.extend([{'op':'const','id':limit,'type':{'kind':'i64'},'value':length},{'op':'lt','id':inside,'left':value,'right':limit},{'op':'not','id':outside,'value':inside},{'op':'if','condition':outside,'then':[{'op':'throw','type':'rust.Panic'}],'else':[]},{'op':'i64ToI32','id':narrowed,'value':value}]);return array,narrowed,element
        fail('UNSUPPORTED_FEATURE','Rust array index type')
    def rust_empty_array(kind,region):
        _,element,length=kind.split(':')
        if length!='0': fail('UNSUPPORTED_FEATURE','Rust empty array type')
        zero=ident();out=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'arrayNew','id':out,'element':descriptor(element),'length':zero}]);return out
    def rust_array_equal(left,right,kind,region):
        _,_,length=kind.split(':');size=ident();zero=ident();one=ident();initial=ident();region.extend([{'op':'const','id':size,'type':{'kind':'i32'},'value':length},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':initial,'type':{'kind':'bool'},'value':True}])
        cursor=ident();same=ident();final_cursor=ident();final_same=ident();within=ident();test=ident();entry=ident();yes=ident();no=ident();false=ident();a=ident();b=ident();equal=ident();next_index=ident()
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':same,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':within}},{'id':no,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}}];blocks.sort(key=lambda block:block['id'])
        region.append({'op':'loop','state':[{'id':cursor,'initial':zero,'result':final_cursor},{'id':same,'initial':initial,'result':final_same}],'condition':[{'op':'lt','id':within,'left':cursor,'right':size},{'op':'cfg','id':test,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks}],'test':test,'body':[{'op':'arrayLoad','id':a,'array':left,'index':cursor},{'op':'arrayLoad','id':b,'array':right,'index':cursor},{'op':'eq','id':equal,'left':a,'right':b},{'op':'add','id':next_index,'left':cursor,'right':one}],'next':[next_index,equal]});return final_same
    def expression(node,region,scope,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','source expression depth')
        kind=node['type'];value=text(node)
        if language=='rust' and kind=='match_expression':
            selector,selector_type=expression(field(node,'value'),region,scope,depth+1)
            if selector_type not in ('bool','i32','i64'): fail('UNSUPPORTED_FEATURE','Rust match value selector')
            match_body=field(node,'body');arms=children(match_body);tests=[];blocks=[];default=None;result_type=None
            if match_body['type']!='match_block' or not arms: fail('UNSUPPORTED_FEATURE','Rust match value body')
            for arm_index,arm in enumerate(arms):
                if arm['type']!='match_arm' or any(part.get('field') not in ('pattern','value') for part in arm['children']): fail('UNSUPPORTED_FEATURE','Rust match value arm')
                pattern=field(arm,'pattern');target=field(arm,'value')
                if pattern['type']!='match_pattern': fail('UNSUPPORTED_FEATURE','Rust match value pattern')
                guards=[part['node'] for part in pattern['children'] if part.get('field')=='condition']
                if len(guards)>1: fail('UNSUPPORTED_FEATURE','Rust match value guard')
                guard=guards[0] if guards else None;entries=[part['node'] for part in pattern['children'] if part.get('field')!='condition']
                head=text(pattern) if guard is None else raw[pattern['start']:guard['start']].decode('utf-8')
                if guard is not None:
                    match=re.fullmatch(r'(.*?)\s+if\s*',head,re.S)
                    if match is None: fail('UNSUPPORTED_FEATURE','Rust match value guard form')
                    head=match.group(1)
                if target['type']=='block':
                    contents=children(target)
                    if len(contents)!=1 or contents[0]['type']=='expression_statement': fail('UNSUPPORTED_FEATURE','Rust match value block')
                    target=contents[0]
                arm_region=[];arm_value,t=expression(target,arm_region,dict(scope),depth+1)
                if t not in ('bool','i32','i64') or result_type is not None and t!=result_type: fail('UNSUPPORTED_FEATURE','Rust match value result type')
                result_type=t;arm_id=ident();blocks.append({'id':arm_id,'params':[],'body':arm_region,'term':{'kind':'yield','value':arm_value}})
                if not entries and head.strip()=='_':
                    if guard is None:
                        if default is not None or arm_index+1!=len(arms): fail('UNSUPPORTED_FEATURE','Rust match value wildcard')
                        default=arm_id
                    else: tests.append((None,arm_id,guard,arm_index))
                    continue
                if len(entries)!=1: fail('UNSUPPORTED_FEATURE','Rust match value pattern')
                labels=children(entries[0]) if entries[0]['type']=='or_pattern' else entries
                if not labels or any(label['type'] not in ('integer_literal','negative_literal','boolean_literal') for label in labels): fail('UNSUPPORTED_FEATURE','Rust match value pattern')
                pattern_text=r'\s*'+r'\s*\|\s*'.join(re.escape(text(label)) for label in labels)+r'\s*'
                if not re.fullmatch(pattern_text,head): fail('UNSUPPORTED_FEATURE','Rust match value compound pattern')
                tests.extend((label,arm_id,guard,arm_index) for label in labels)
            if default is None and selector_type=='bool' and tests and all(label is not None and label['type']=='boolean_literal' and guard is None for label,_,guard,_ in tests) and {text(label) for label,_,_,_ in tests}=={'true','false'}:
                default=tests[-1][1];tests=tests[:-1]
            if default is None: fail('UNSUPPORTED_FEATURE','Rust match value exhaustiveness')
            test_ids=[ident() for _ in tests]
            for index,(label,arm_id,guard,arm_index) in enumerate(tests):
                test_region=[];other=test_ids[index+1] if index+1<len(tests) else default
                if label is None:
                    condition,ct=expression(guard,test_region,scope,depth+1)
                    if ct!='bool': fail('UNSUPPORTED_FEATURE','Rust match value guard type')
                    blocks.append({'id':test_ids[index],'params':[],'body':test_region,'term':{'kind':'branch','condition':condition,'trueTarget':arm_id,'trueArgs':[],'falseTarget':other,'falseArgs':[]}});continue
                right,t=expression(label,test_region,scope,depth+1)
                if t!=selector_type: fail('UNSUPPORTED_FEATURE','Rust match value pattern type')
                equal=ident();test_region.append({'op':'eq','id':equal,'left':selector,'right':right});matched=arm_id
                if guard is not None:
                    guard_region=[];guard_value,gt=expression(guard,guard_region,scope,depth+1)
                    if gt!='bool': fail('UNSUPPORTED_FEATURE','Rust match value guard type')
                    matched=ident();guard_other=next((test_ids[j] for j in range(index+1,len(tests)) if tests[j][3]>arm_index),default)
                    blocks.append({'id':matched,'params':[],'body':guard_region,'term':{'kind':'branch','condition':guard_value,'trueTarget':arm_id,'trueArgs':[],'falseTarget':guard_other,'falseArgs':[]}})
                blocks.append({'id':test_ids[index],'params':[],'body':test_region,'term':{'kind':'branch','condition':equal,'trueTarget':matched,'trueArgs':[],'falseTarget':other,'falseArgs':[]}})
            result=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':descriptor(result_type),'entry':test_ids[0] if test_ids else default,'args':[],'blocks':blocks});return result,result_type
        if language=='csharp' and kind=='switch_expression':
            parts=children(node)
            if len(parts)<2: fail('UNSUPPORTED_FEATURE','C# switch value form')
            selector,selector_type=expression(parts[0],region,scope,depth+1)
            if selector_type not in ('bool','i32'): fail('UNSUPPORTED_FEATURE','C# switch value selector')
            tests=[];blocks=[];default=None;result_type=None;bool_patterns=set();only_bool=True
            def literals(pattern):
                if pattern['type']=='or_pattern':
                    values=literals(field(pattern,'left'))+literals(field(pattern,'right'))
                    if not re.fullmatch(r'\s*'+r'\s+or\s+'.join(re.escape(text(value)) for value in values)+r'\s*',text(pattern)): fail('UNSUPPORTED_FEATURE','C# switch value compound pattern')
                    return values
                values=children(pattern)
                if pattern['type']!='constant_pattern' or len(values)!=1: fail('UNSUPPORTED_FEATURE','C# switch value pattern')
                value=values[0];raw_value=text(value)
                if not (value['type']=='boolean_literal' and raw_value in ('true','false') or value['type'] in ('integer_literal','prefix_unary_expression') and re.fullmatch(r'-?(?:0|[1-9][0-9]*)',raw_value)): fail('UNSUPPORTED_FEATURE','C# switch value literal')
                return [value]
            for index,arm in enumerate(parts[1:]):
                members=children(arm)
                if arm['type']!='switch_expression_arm' or len(members) not in (2,3): fail('UNSUPPORTED_FEATURE','C# switch value guard')
                pattern=members[0];target=members[-1];guard=None
                if len(members)==3:
                    guard_nodes=children(members[1])
                    if members[1]['type']!='when_clause' or len(guard_nodes)!=1: fail('UNSUPPORTED_FEATURE','C# switch value guard')
                    guard=guard_nodes[0];only_bool=False
                arm_region=[];arm_value,t=expression(target,arm_region,dict(scope),depth+1)
                if t not in ('bool','i32','i64','text') or result_type is not None and t!=result_type: fail('UNSUPPORTED_FEATURE','C# switch value result type')
                result_type=t;arm_id=ident();blocks.append({'id':arm_id,'params':[],'body':arm_region,'term':{'kind':'yield','value':arm_value}})
                if pattern['type']=='discard':
                    if guard is None:
                        if default is not None or index+2!=len(parts): fail('UNSUPPORTED_FEATURE','C# switch value default')
                        default=arm_id
                    else: tests.append((None,arm_id,guard,index))
                    continue
                for label in literals(pattern):
                    if guard is None and label['type']=='boolean_literal': bool_patterns.add(text(label))
                    else: only_bool=False
                    tests.append((label,arm_id,guard,index))
            if default is None and selector_type=='bool' and only_bool and bool_patterns=={'true','false'} and tests:
                default=tests[-1][1];tests=tests[:-1]
            if default is None: fail('UNSUPPORTED_FEATURE','C# switch value exhaustiveness')
            test_ids=[ident() for _ in tests]
            for index,(label,arm_id,guard,arm_index) in enumerate(tests):
                test_region=[];other=test_ids[index+1] if index+1<len(tests) else default
                if label is None:
                    condition,ct=expression(guard,test_region,scope,depth+1)
                    if ct!='bool': fail('UNSUPPORTED_FEATURE','C# switch value guard type')
                    blocks.append({'id':test_ids[index],'params':[],'body':test_region,'term':{'kind':'branch','condition':condition,'trueTarget':arm_id,'trueArgs':[],'falseTarget':other,'falseArgs':[]}});continue
                right,t=expression(label,test_region,scope,depth+1)
                if t!=selector_type: fail('UNSUPPORTED_FEATURE','C# switch value pattern type')
                equal=ident();test_region.append({'op':'eq','id':equal,'left':selector,'right':right});matched=arm_id
                if guard is not None:
                    guard_region=[];guard_value,gt=expression(guard,guard_region,scope,depth+1)
                    if gt!='bool': fail('UNSUPPORTED_FEATURE','C# switch value guard type')
                    matched=ident();guard_other=next((test_ids[j] for j in range(index+1,len(tests)) if tests[j][3]>arm_index),default)
                    blocks.append({'id':matched,'params':[],'body':guard_region,'term':{'kind':'branch','condition':guard_value,'trueTarget':arm_id,'trueArgs':[],'falseTarget':guard_other,'falseArgs':[]}})
                blocks.append({'id':test_ids[index],'params':[],'body':test_region,'term':{'kind':'branch','condition':equal,'trueTarget':matched,'trueArgs':[],'falseTarget':other,'falseArgs':[]}})
            result=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':descriptor(result_type),'entry':test_ids[0] if test_ids else default,'args':[],'blocks':blocks});return result,result_type
        if language=='kotlin' and kind=='when_expression':
            parts=children(node);subjects=[part for part in parts if part['type']=='when_subject'];entries=[part for part in parts if part['type']=='when_entry']
            if len(subjects)>1 or len(subjects)+len(entries)!=len(parts) or subjects and len(children(subjects[0]))!=1: fail('UNSUPPORTED_FEATURE','Kotlin when value subject')
            selector=None;selector_type=None
            if subjects:
                selector,selector_type=expression(children(subjects[0])[0],region,scope,depth+1)
                if selector_type not in ('bool','i32','i64','text'): fail('UNSUPPORTED_FEATURE','Kotlin when value selector type')
            tests=[];blocks=[];default=None;result_type=None;bool_patterns=set();only_bool=True
            for entry_index,entry in enumerate(entries):
                labels=[part['node'] for part in entry['children'] if part['field']=='condition'];bodies=[part['node'] for part in entry['children'] if part['field'] is None]
                if len(bodies)!=1: fail('UNSUPPORTED_FEATURE','Kotlin when value arm')
                target=bodies[0]
                if target['type']=='block':
                    contents=children(target)
                    if len(contents)!=1: fail('UNSUPPORTED_FEATURE','Kotlin when value block')
                    target=contents[0]
                arm_region=[];arm_value,t=expression(target,arm_region,dict(scope),depth+1)
                if t not in ('bool','i32','i64','text') or result_type is not None and t!=result_type: fail('UNSUPPORTED_FEATURE','Kotlin when value result type')
                result_type=t;arm_id=ident();blocks.append({'id':arm_id,'params':[],'body':arm_region,'term':{'kind':'yield','value':arm_value}})
                if not labels:
                    if default is not None or entry_index+1!=len(entries) or not text(entry).lstrip().startswith('else'): fail('UNSUPPORTED_FEATURE','Kotlin when value else')
                    default=arm_id;continue
                for label in labels:
                    if selector is not None:
                        if label['type'] not in ('number_literal','boolean_literal','identifier','unary_expression','string_literal') or label['type']=='identifier' and text(label) not in ('true','false') or label['type']=='unary_expression' and not re.fullmatch(r'-(?:0|[1-9][0-9]*)',text(label)): fail('UNSUPPORTED_FEATURE','Kotlin when value pattern')
                        if text(label) in ('true','false'): bool_patterns.add(text(label))
                        else: only_bool=False
                    tests.append((label,arm_id))
            if default is None and selector_type=='bool' and only_bool and bool_patterns=={'true','false'} and tests:
                default=tests[-1][1];tests=tests[:-1]
            if default is None: fail('UNSUPPORTED_FEATURE','Kotlin when value exhaustiveness')
            test_ids=[ident() for _ in tests]
            for index,(label,arm_id) in enumerate(tests):
                test_region=[];right,t=expression(label,test_region,scope,depth+1)
                if selector is None:
                    if t!='bool': fail('UNSUPPORTED_FEATURE','Kotlin when value condition')
                    condition=right
                else:
                    if t!=selector_type: fail('UNSUPPORTED_FEATURE','Kotlin when value pattern type')
                    condition=ident();test_region.append({'op':'eq','id':condition,'left':selector,'right':right})
                other=test_ids[index+1] if index+1<len(tests) else default
                blocks.append({'id':test_ids[index],'params':[],'body':test_region,'term':{'kind':'branch','condition':condition,'trueTarget':arm_id,'trueArgs':[],'falseTarget':other,'falseArgs':[]}})
            result=ident();blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':descriptor(result_type),'entry':test_ids[0] if test_ids else default,'args':[],'blocks':blocks});return result,result_type
        if language=='rust' and kind=='unit_expression':
            return None,'rustunit'
        if language=='rust' and kind=='array_expression':
            items=children(node)
            lengths=[part['node'] for part in node['children'] if part['field']=='length']
            if lengths:
                if len(lengths)!=1 or len(items)!=2 or lengths[0]['type']!='integer_literal' or not re.fullmatch(r'(?:0|[1-9][0-9]*)',text(lengths[0])): fail('UNSUPPORTED_FEATURE','Rust repeated array length')
                length=int(text(lengths[0]))
                if length>1000000 or rust_usize_bits is None and length>65535: fail('RESOURCE_LIMIT','Rust repeated array length')
                item,t=expression(items[0],region,scope,depth+1)
                if t not in ('i32','i64','bool'): fail('UNSUPPORTED_FEATURE','Rust repeated array element')
                size=ident();zero=ident();one=ident();out=ident();cursor=ident();final=ident();test=ident();next_index=ident()
                region.extend([{'op':'const','id':size,'type':{'kind':'i32'},'value':str(length)},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':out,'element':descriptor(t),'length':size},{'op':'loop','state':[{'id':cursor,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':cursor,'right':size}],'test':test,'body':[{'op':'arrayStore','array':out,'index':cursor,'value':item},{'op':'add','id':next_index,'left':cursor,'right':one}],'next':[next_index]}]);return out,'rustarray:'+t+':'+str(length)
            if not items: fail('UNSUPPORTED_FEATURE','Rust array initializer form')
            values=[expression(item,region,scope,depth+1) for item in items];element=values[0][1]
            if element not in ('i32','i64','bool') or any(t!=element for _,t in values) or len(values)>1000000: fail('UNSUPPORTED_FEATURE','Rust array element type')
            if rust_usize_bits is None and len(values)>65535: fail('UNSUPPORTED_FEATURE','Rust array target width unspecified')
            size=ident();out=ident();region.extend([{'op':'const','id':size,'type':{'kind':'i32'},'value':str(len(values))},{'op':'arrayNew','id':out,'element':descriptor(element),'length':size}])
            for i,(value,_) in enumerate(values):
                index=ident();region.extend([{'op':'const','id':index,'type':{'kind':'i32'},'value':str(i)},{'op':'arrayStore','array':out,'index':index,'value':value}])
            return out,'rustarray:'+element+':'+str(len(values))
        if language=='rust' and kind=='index_expression':
            array,index,element=rust_array_location(node,region,scope,depth);out=ident();region.append({'op':'arrayLoad','id':out,'array':array,'index':index});return out,element
        if value in ('true','false') and kind in ('boolean_literal','boolean','true','false','identifier'):
            out=ident();region.append({'op':'const','id':out,'type':{'kind':'bool'},'value':value=='true'});return out,'bool'
        if language=='csharp' and kind=='interpolated_string_expression':
            if not value.startswith('$\"') or not value.endswith('\"') or any(part['type'] not in ('interpolation_start','string_content','escape_sequence','interpolation') for part in children(node)): fail('UNSUPPORTED_FEATURE','C# interpolated string form')
            parts=[part for part in children(node) if part['type']=='interpolation'];cursor=node['start']+2;end=node['end']-1;result=None
            def add(part):
                nonlocal result
                if result is None: result=part
                else: out=ident();region.append({'op':'concat','id':out,'left':result,'right':part});result=out
            def literal(start,stop):
                if start==stop: return
                try: fragment=raw[start:stop].decode('utf-8')
                except UnicodeError: fail('INVALID_FORMAT','C# string Unicode')
                if '{' in fragment or '}' in fragment: fail('UNSUPPORTED_FEATURE','C# escaped interpolation braces')
                out=ident();region.append({'op':'text','id':out,'units':csharp_quoted_string('\"'+fragment+'\"')});add(out)
            for part in parts:
                if part['start']<cursor or part['end']>end: fail('INVALID_FORMAT','C# interpolation range')
                literal(cursor,part['start']);inside=[item for item in children(part) if item['type']!='interpolation_brace']
                if len(inside)!=1: fail('UNSUPPORTED_FEATURE','C# interpolation alignment or format')
                item,t=expression(inside[0],region,scope,depth+1)
                if t!='text': fail('UNSUPPORTED_FEATURE','C# interpolation conversion')
                empty=ident();text_id=ident();region.extend([{'op':'text','id':empty,'units':[]},{'op':'textOrElse','id':text_id,'text':item,'fallback':empty}]);add(text_id);cursor=part['end']
            literal(cursor,end)
            if result is None: result=ident();region.append({'op':'text','id':result,'units':[]})
            return result,'text'
        if language=='csharp' and kind=='string_literal':
            out=ident();region.append({'op':'text','id':out,'units':csharp_quoted_string(value)});return out,'text'
        if language=='csharp' and kind=='null_literal':
            out=ident();region.append({'op':'const','id':out,'type':{'kind':'text','nullable':True},'value':None});return out,'text'
        if language=='kotlin' and kind=='string_literal':
            if not value.startswith('\"') or value.startswith('\"\"\"') or not value.endswith('\"'): fail('UNSUPPORTED_FEATURE','Kotlin string literal form')
            interpolations={part['start']:part for part in children(node) if part['type']=='interpolation'}
            if any(part['type'] not in ('string_content','interpolation','escape_sequence') for part in children(node)): fail('UNSUPPORTED_FEATURE','Kotlin string interpolation')
            data=raw[node['start']+1:node['end']-1];offset=node['start']+1;cursor=0;literal=bytearray();result=None
            def add(part):
                nonlocal result
                if result is None: result=part
                else:
                    out=ident();region.append({'op':'concat','id':out,'left':result,'right':part});result=out
            def flush():
                if literal:
                    try: part=literal.decode('utf-8')
                    except UnicodeError: fail('INVALID_FORMAT','Kotlin string Unicode')
                    out=ident();region.append({'op':'text','id':out,'units':kotlin_quoted_string('\"'+part+'\"')});literal.clear();add(out)
            while cursor<len(data):
                byte=data[cursor]
                if byte==92:
                    if cursor+1>=len(data): fail('UNSUPPORTED_FEATURE','Kotlin trailing escape')
                    literal.extend(data[cursor:cursor+2]);cursor+=2;continue
                if byte!=36: literal.append(byte);cursor+=1;continue
                flush();absolute=offset+cursor
                if absolute in interpolations:
                    part=interpolations[absolute];inside=children(part)
                    if len(inside)!=1: fail('UNSUPPORTED_FEATURE','Kotlin template expression')
                    value_id,t=expression(inside[0],region,scope,depth+1);cursor=part['end']-offset
                else:
                    match=re.match(rb'[A-Za-z_][A-Za-z0-9_]*',data[cursor+1:])
                    if not match or cursor+1+len(match.group())<len(data) and data[cursor+1+len(match.group())]>=128: fail('UNSUPPORTED_FEATURE','Kotlin template name')
                    start=absolute+1;end=start+len(match.group());synthetic={'type':'identifier','start':start,'end':end,'children':[]}
                    value_id,t=expression(synthetic,region,scope,depth+1);cursor+=1+len(match.group())
                value_id=kotlin_to_text(value_id,t,region)
                add(value_id)
            flush()
            if result is None: result=ident();region.append({'op':'text','id':result,'units':[]})
            return result,'text'
        if language=='php' and kind in ('string','encapsed_string'):
            if any(part['type'] not in ('string_content','escape_sequence','variable_name') for part in children(node)): fail('UNSUPPORTED_FEATURE','PHP string interpolation')
            variables=[part for part in children(node) if part['type']=='variable_name']
            if not variables:
                out=ident();region.append({'op':'bytes','id':out,'units':list(php_quoted_string(value))});return out,'bytes'
            if kind!='encapsed_string' or not value.startswith('\"') or not value.endswith('\"'): fail('UNSUPPORTED_FEATURE','PHP interpolation form')
            cursor=node['start']+1;end=node['end']-1;result=None
            def add_bytes(part):
                nonlocal result
                if result is None: result=part
                else: out=ident();region.append({'op':'bytesConcat','id':out,'left':result,'right':part});result=out
            def literal_bytes(start,stop):
                if start==stop: return
                try: fragment=raw[start:stop].decode('utf-8')
                except UnicodeError: fail('INVALID_FORMAT','PHP string Unicode')
                out=ident();region.append({'op':'bytes','id':out,'units':list(php_quoted_string('\"'+fragment+'\"'))});add_bytes(out)
            for part in variables:
                if part['start']<cursor or part['end']>end: fail('INVALID_FORMAT','PHP interpolation range')
                braced=part['start']>cursor and part['end']<end and raw[part['start']-1:part['start']]==b'{' and raw[part['end']:part['end']+1]==b'}'
                literal_bytes(cursor,part['start']-1 if braced else part['start']);item,t=expression(part,region,scope,depth+1)
                if t!='bytes': fail('UNSUPPORTED_FEATURE','PHP interpolation conversion')
                add_bytes(item);cursor=part['end']+1 if braced else part['end']
            literal_bytes(cursor,end)
            if result is None: result=ident();region.append({'op':'bytes','id':result,'units':[]})
            return result,'bytes'
        if language=='lua' and kind=='string':
            out=ident();region.append({'op':'bytes','id':out,'units':list(lua_short_string(value))});return out,'bytes'
        if language=='lua' and kind=='nil':
            null=ident();out=ident();region.append({'op':'const','id':null,'type':{'kind':'text','nullable':True},'value':None});region.append({'op':'dynamicBox','id':out,'value':null});return out,'dynamic'
        if language=='lua' and kind=='table_constructor':
            out=ident();region.append({'op':'dictNew','id':out,'element':{'kind':'dynamic'}});position=0
            for item in children(node):
                if item['type']!='field': fail('UNSUPPORTED_FEATURE','Lua table constructor field')
                parts=children(item);value_node=field(item,'value')
                if len(parts)==1:
                    position+=1;index=ident();key_value=ident();region.extend([{'op':'const','id':index,'type':{'kind':'i64'},'value':str(position)},{'op':'dynamicBox','id':key_value,'value':index}]);encoded=lua_integer_key(index,region)
                elif len(parts)==2:
                    key=field(item,'name');prefix=raw[item['start']:key['start']].decode('utf-8').strip();between=raw[key['end']:value_node['start']].decode('utf-8').strip()
                    if not prefix and between=='=' and key['type']=='identifier' and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',text(key)): encoded,key_value=lua_key(text(key).encode('utf-8').decode('latin-1'),region,scope,depth+1)
                    elif prefix=='[' and re.fullmatch(r'\]\s*=',between): encoded,key_value=lua_key(key,region,scope,depth+1)
                    else: fail('UNSUPPORTED_FEATURE','Lua table key')
                else: fail('UNSUPPORTED_FEATURE','Lua table constructor field')
                value,t=expression(value_node,region,scope,depth+1);lua_table_store(out,encoded,key_value,value,t,region,raw=True)
            return out,'luatable'
        if language=='lua' and kind in ('dot_index_expression','bracket_index_expression'):
            target,name=lua_index(node);receiver,t=expression(target,region,scope,depth+1);receiver=lua_table_receiver(receiver,t,region);key,_=lua_key(name,region,scope,depth+1)
            receiver,exists=lua_follow(receiver,key,'index',region)
            return lua_raw_value(receiver,key,exists,region),'dynamic'
        if language=='kotlin' and kind=='this_expression':
            if text(node)!='this' or '@this' not in scope: fail('UNSUPPORTED_FEATURE','Kotlin this receiver')
            return scope['@this']
        if language=='rust' and kind=='self':
            if '@this' not in scope: fail('UNRESOLVED_BINDING','Rust self receiver')
            return scope['@this']
        if language=='rust' and kind=='struct_expression':
            name=text(field(node,'name'));fields=class_specs.get(name)
            if fields is None or len(children(node))!=2: fail('UNSUPPORTED_FEATURE','Rust struct expression')
            values={}
            for item in children(field(node,'body')):
                if item['type']!='field_initializer' or len(children(item))!=2: fail('UNSUPPORTED_FEATURE','Rust struct initializer')
                member=text(field(item,'field'));match=[f for f in fields if f[0]==member]
                if len(match)!=1 or member in values: fail('INVALID_PROGRAM','Rust struct field initializer')
                value,t=expression(field(item,'value'),region,scope,depth+1)
                if t!=match[0][1]: fail('INVALID_PROGRAM','Rust struct initializer type')
                if t.startswith('class:'): value=rust_copy(value,t,region)
                values[member]=value
            if set(values)!={f[0] for f in fields}: fail('INVALID_PROGRAM','Rust struct initializer fields')
            out=ident();region.append({'op':'alloc','id':out,'class':class_ids[name],'fields':values});return out,'class:'+name
        if language=='rust' and kind=='field_expression':
            target=field(node,'value');member=field(node,'field')
            if member['type']!='field_identifier' or raw[target['end']:member['start']].decode('utf-8')!='.': fail('UNSUPPORTED_FEATURE','Rust field access')
            receiver,t=expression(target,region,scope,depth+1);name=text(member);fields=class_specs.get(rust_nominal(t),[])
            match=[item for item in fields if item[0]==name]
            if not match: fail('UNRESOLVED_BINDING','Rust struct field')
            out=ident();region.append({'op':'load','id':out,'object':receiver,'field':name});return out,match[0][1]
        if kind in ('identifier','variable_name'):
            if language=='php' and value=='$this' and '@this' in scope: return scope['@this']
            if language=='rust' and value in scope and scope[value][0] in moved_refs: fail('UNSUPPORTED_FEATURE','Rust use after move')
            if value not in scope:
                receiver=scope.get('@this');fields=class_specs.get(receiver[1][6:],[]) if receiver else []
                match=[item for item in fields if item[0]==value]
                if not match: fail('UNRESOLVED_BINDING','source variable')
                out=ident();region.append({'op':'load','id':out,'object':receiver[0],'field':value});return out,match[0][1]
            return scope[value]
        if language=='php' and kind=='member_access_expression':
            target=field(node,'object');member=field(node,'name')
            if member['type']!='name' or raw[target['end']:member['start']].decode('utf-8').strip()!='->': fail('UNSUPPORTED_FEATURE','PHP property access')
            receiver,t=expression(target,region,scope,depth+1);name=text(member);fields=class_specs.get(t[6:],[]) if t.startswith('class:') else []
            match=[item for item in fields if item[0]==name]
            if not match: fail('UNRESOLVED_BINDING','PHP class property')
            out=ident();region.append({'op':'load','id':out,'object':receiver,'field':name});return out,match[0][1]
        if language=='php' and kind=='object_creation_expression':
            bits=children(node)
            if len(bits)!=2 or bits[0]['type']!='name' or bits[1]['type']!='arguments': fail('UNSUPPORTED_FEATURE','PHP object creation')
            name=text(bits[0])
            if name not in php_constructors: fail('UNRESOLVED_BINDING','PHP constructor')
            params,writes=php_constructors[name];values=[]
            for arg in children(bits[1]):
                nested=children(arg)
                if arg['type']!='argument' or len(nested)!=1 or text(arg).strip()!=text(nested[0]).strip(): fail('UNSUPPORTED_FEATURE','PHP constructor argument')
                values.append(expression(nested[0],region,scope,depth+1))
            if [kind for _,kind in values]!=[kind for _,kind in params]: fail('INVALID_PROGRAM','PHP constructor signature')
            by_name={name:value for (name,_),(value,_) in zip(params,values)}
            out=ident();region.append({'op':'alloc','id':out,'class':class_ids[name],'fields':{field:by_name[writes[field]] for field,_,_ in class_specs[name]}});return out,'class:'+name
        if language=='php' and kind=='member_call_expression':
            target=field(node,'object');member=field(node,'name')
            if member['type']!='name' or raw[target['end']:member['start']].decode('utf-8').strip()!='->': fail('UNSUPPORTED_FEATURE','PHP method target')
            receiver=expression(target,region,scope,depth+1)
            if not receiver[1].startswith('class:'): fail('INVALID_PROGRAM','PHP method receiver')
            key=receiver[1][6:]+'.'+text(member).lower()
            if key not in functions: fail('UNRESOLVED_BINDING','PHP instance method')
            values=[receiver]
            for arg in children(field(node,'arguments')):
                nested=children(arg)
                if arg['type']!='argument' or len(nested)!=1 or text(arg).strip()!=text(nested[0]).strip(): fail('UNSUPPORTED_FEATURE','PHP method argument')
                values.append(expression(nested[0],region,scope,depth+1))
            fid,expected,returns=functions[key]
            if [t for _,t in values]!=expected: fail('INVALID_PROGRAM','PHP method signature')
            out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[value for value,_ in values]});return out,returns
        if language=='csharp' and kind=='member_access_expression':
            (receiver,t),member=csharp_receiver(node,region,scope,depth+1);name=text(member);fields=class_specs.get(t[6:],[]) if t.startswith('class:') else []
            if t=='text' and name=='Length':
                nullable=csharp_nullable_text(receiver,region);null=ident();is_null=ident();out=ident()
                region.extend([{'op':'const','id':null,'type':{'kind':'text','nullable':True},'value':None},{'op':'eq','id':is_null,'left':nullable,'right':null},{'op':'if','condition':is_null,'then':[{'op':'throw','type':'System.NullReferenceException'}],'else':[]},{'op':'length','id':out,'text':receiver}]);return out,'i32'
            match=[item for item in fields if item[0]==name]
            if not match: fail('UNRESOLVED_BINDING','C# class field')
            out=ident();region.append({'op':'load','id':out,'object':receiver,'field':name});return out,match[0][1]
        if language=='csharp' and kind=='object_creation_expression':
            name=text(field(node,'type'));key=name+'.@constructor'
            if name not in class_specs or key not in functions or len(children(node))!=2: fail('UNSUPPORTED_FEATURE','C# object creation')
            values=[]
            for arg in children(field(node,'arguments')):
                nested=children(arg)
                if arg['type']!='argument' or len(nested)!=1 or text(arg).strip()!=text(nested[0]).strip(): fail('UNSUPPORTED_FEATURE','C# constructor argument')
                values.append(expression(nested[0],region,scope,depth+1))
            fid,expected,_=functions[key]
            if len(values)!=len(expected)-1: fail('INVALID_PROGRAM','C# constructor signature')
            values=[(source_convert(value,kind,want,region),want) for (value,kind),want in zip(values,expected[1:])]
            fields={}
            for field_name,kind,_ in class_specs[name]:
                value=ident();region.append({'op':'const','id':value,'type':descriptor(kind),'value':None if kind=='text' else False if kind=='bool' else '0'});fields[field_name]=value
            obj=ident();region.append({'op':'alloc','id':obj,'class':class_ids[name],'fields':fields});region.append({'op':'callUnit','callee':fid,'args':[obj]+[value for value,_ in values]});return obj,'class:'+name
        if language=='kotlin' and kind=='navigation_expression':
            parts=children(node)
            if len(parts)!=2 or parts[1]['type']!='identifier' or raw[parts[0]['end']:parts[1]['start']].decode('utf-8')!='.': fail('UNSUPPORTED_FEATURE','Kotlin property access')
            receiver,t=expression(parts[0],region,scope,depth+1);name=text(parts[1]);fields=class_specs.get(t[6:],[]) if t.startswith('class:') else []
            if t=='text' and name=='length':
                out=ident();region.append({'op':'length','id':out,'text':receiver});return out,'i32'
            match=[item for item in fields if item[0]==name]
            if not match: fail('UNRESOLVED_BINDING','Kotlin class field')
            out=ident();region.append({'op':'load','id':out,'object':receiver,'field':name});return out,match[0][1]

        if kind in ('integer_literal','number_literal','integer','number'):
            numeric,n=integer_literal(value)
            out=ident();region.append({'op':'const','id':out,'type':descriptor(numeric),'value':str(n)});return out,numeric
        if language in ('rust','csharp') and kind in ('type_cast_expression','cast_expression'):
            target=check_type(field(node,'type'));value,t=expression(field(node,'value'),region,scope,depth+1)
            if language=='rust' and t in ('i32','i64','u8','u16','u32','u64') and target in ('i32','i64','u8','u16','u32','u64') and (t.startswith('u') or target.startswith('u')):
                if t=='i32': wide=ident();region.append({'op':'i32ToBigint','id':wide,'value':value});value=wide
                elif t=='i64': value=signed_i64_to_bigint(region,ident,value)
                if target.startswith('u'): return unsigned_normalize(region,value,target),target
                return bigint_to_signed_width(region,ident,value,target),target
            if language=='rust' and t=='rustusize' and target=='rustusize': return value,'rustusize'
            if language=='rust' and t=='rustusize' and target=='i64': return value,'i64'
            if language=='rust' and t=='rustusize' and target=='i32': out=ident();region.append({'op':'i64ToI32','id':out,'value':value});return out,'i32'
            if target=='i64' and t in ('i32','i64'):
                if t=='i32': out=ident();region.append({'op':'i32ToI64','id':out,'value':value});value=out
                return value,'i64'
            if target=='i32' and t=='i32': return value,'i32'
            if language=='rust' and target=='i32' and t=='i64': out=ident();region.append({'op':'i64ToI32','id':out,'value':value});return out,'i32'
            fail('UNSUPPORTED_FEATURE','source numeric cast')
        if kind in ('parenthesized_expression',):
            parts=children(node)
            if len(parts)!=1: fail('UNSUPPORTED_FEATURE','source parentheses')
            return expression(parts[0],region,scope,depth+1)
        if kind in ('unary_expression','prefix_unary_expression','unary_op_expression','negative_literal'):
            parts=children(node)
            if len(parts)!=1: fail('UNSUPPORTED_FEATURE','source unary expression')
            prefix=raw[node['start']:parts[0]['start']].decode('utf-8').strip()
            if language=='rust' and prefix=='*':
                value,t=expression(parts[0],region,scope,depth+1)
                if t.startswith('rustmutborrow:'):
                    _,element,array_name=t.split(':',2)
                    if array_name not in scope: fail('UNRESOLVED_BINDING','Rust array borrow')
                    out=ident();region.append({'op':'arrayLoad','id':out,'array':scope[array_name][0],'index':value});return out,element
                if not t.startswith('rustborrowval:'): fail('UNSUPPORTED_FEATURE','Rust dereference type')
                return value,t.split(':',1)[1]
            if language=='lua' and prefix=='#':
                value,t=expression(parts[0],region,scope,depth+1)
                return lua_length(value,t,region),'i64'
            if prefix=='-' and parts[0]['type'] in ('integer_literal','number_literal','integer','number'):
                numeric,n=integer_literal(text(parts[0]),negative=True)
                out=ident();region.append({'op':'const','id':out,'type':descriptor(numeric),'value':str(n)});return out,numeric
            if language=='lua' and prefix=='-':
                value_id,t=expression(parts[0],region,scope,depth+1)
                if t!='i64': fail('UNSUPPORTED_FEATURE','Lua unary numeric type')
                zero=ident();out=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i64'},'value':'0'},{'op':'sub','id':out,'left':zero,'right':value_id}]);return out,'i64'
            if prefix in ('!','~') and language in ('rust','csharp','php','lua'):
                value_id,t=expression(parts[0],region,scope,depth+1)
                if t in ('u8','u16','u32','u64') and prefix=='!' and language=='rust': return unsigned_normalize(region,bit_not(region,ident,value_id,'bigint'),t),t
                if t in ('i32','i64') and (prefix=='~' and language in ('csharp','php','lua') or prefix=='!' and language=='rust'):
                    return bit_not(region,ident,value_id,t),t
                if prefix=='!' and t=='bool':
                    out=ident();region.append({'op':'not','id':out,'value':value_id});return out,'bool'
                fail('UNSUPPORTED_FEATURE','source bitwise operand')
            if prefix in ('!','not'):
                value_id,t=expression(parts[0],region,scope,depth+1)
                if language=='lua': value_id=lua_truth(value_id,t,region)
                elif t!='bool': fail('UNSUPPORTED_FEATURE','source truthiness')
                out=ident();region.append({'op':'not','id':out,'value':value_id});return out,'bool'
            fail('UNSUPPORTED_FEATURE','source unary operator')
        if language=='csharp' and kind=='checked_expression':
            parts=children(node)
            if len(parts)!=1 or not re.match(r'\Aunchecked\s*\(',value): fail('UNSUPPORTED_FEATURE','C# checked arithmetic')
            def unchecked_expr(part,level):
                if level>64: fail('RESOURCE_LIMIT','C# arithmetic depth')
                if part['type']=='parenthesized_expression':
                    inner=children(part)
                    if len(inner)!=1: fail('UNSUPPORTED_FEATURE','C# parentheses')
                    return unchecked_expr(inner[0],level+1)
                if part['type']=='cast_expression' and text(field(part,'type'))=='int':
                    value,t=unchecked_expr(field(part,'value'),level+1)
                    if t=='i32': return value,t
                    if t=='i64': out=ident();region.append({'op':'i64ToI32','id':out,'value':value});return out,'i32'
                    fail('UNSUPPORTED_FEATURE','C# unchecked numeric cast')
                if part['type']=='binary_expression':
                    left_node=field(part,'left');right_node=field(part,'right');operator=raw[left_node['end']:right_node['start']].decode('utf-8').strip()
                    if operator in ('+','-','*'):
                        left,lt=unchecked_expr(left_node,level+1);right,rt=unchecked_expr(right_node,level+1)
                        if lt not in ('i32','i64') or rt not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','C# arithmetic conversion')
                        promoted='i64' if 'i64' in (lt,rt) else 'i32';left=source_convert(left,lt,promoted,region);right=source_convert(right,rt,promoted,region)
                        out=ident();region.append({'op':{'+':'add','-':'sub','*':'mul'}[operator],'id':out,'left':left,'right':right});return out,promoted
                return expression(part,region,scope,level+1)
            return unchecked_expr(parts[0],depth+1)
        if kind=='conditional_expression' and language in ('csharp','php'):
            test=field(node,'condition');yes_node=field(node,'body' if language=='php' else 'consequence');no_node=field(node,'alternative')
            condition,t=expression(test,region,scope,depth+1)
            if t!='bool': fail('UNSUPPORTED_FEATURE','source truthiness')
            yes_body=[];yes_value,yes_type=expression(yes_node,yes_body,scope,depth+1)
            no_body=[];no_value,no_type=expression(no_node,no_body,scope,depth+1)
            if yes_type!=no_type: fail('UNSUPPORTED_FEATURE','source conditional type')
            entry=ident();yes=ident();no=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                    {'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_value}},
                    {'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_value}}]
            blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':descriptor(yes_type),'entry':entry,'args':[],'blocks':blocks});return out,yes_type
        if language=='kotlin' and kind=='infix_expression':
            parts=children(node)
            if len(parts)!=3 or parts[1]['type']!='identifier' or text(parts[1]) not in ('and','or','xor','shl','shr','ushr'): fail('UNSUPPORTED_FEATURE','Kotlin infix operator')
            left,lt=expression(parts[0],region,scope,depth+1);right,rt=expression(parts[2],region,scope,depth+1);operator=text(parts[1])
            if operator in ('shl','shr','ushr'):
                if lt not in ('i32','i64') or rt!='i32': fail('UNSUPPORTED_FEATURE','Kotlin shift operands')
                count=masked_shift_count(region,ident,right,32 if lt=='i32' else 64)
                return bit_shift(region,ident,left,count,lt,{'shl':'left','shr':'right','ushr':'unsignedRight'}[operator]),lt
            if lt!=rt or lt not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','Kotlin bitwise operands')
            return bit_binary(region,ident,left,right,lt,operator),lt
        if kind=='binary_expression':
            left_node=field(node,'left');right_node=field(node,'right')
            operator=raw[left_node['end']:right_node['start']].decode('utf-8').strip()
            logical={'csharp':{'&&':'and','||':'or'},'kotlin':{'&&':'and','||':'or'},'rust':{'&&':'and','||':'or'},'php':{'&&':'and','||':'or','and':'and','or':'or'},'lua':{'and':'and','or':'or'}}[language].get(operator)
            if logical is not None:
                left,lt=expression(left_node,region,scope,depth+1)
                if language=='lua':
                    condition=lua_truth(left,lt,region);rhs=[];right,rt=expression(right_node,rhs,scope,depth+1);result_type=lt
                    if lt=='luakey': lt='dynamic'
                    if rt=='luakey': rt='dynamic'
                    result_type=lt
                    if lt!=rt:
                        if lt!='dynamic': boxed=ident();region.append({'op':'dynamicBox','id':boxed,'value':left});left=boxed
                        if rt!='dynamic': boxed=ident();rhs.append({'op':'dynamicBox','id':boxed,'value':right});right=boxed
                        result_type='dynamic'
                    entry=ident();yes=ident();no=ident();out=ident();is_and=logical=='and'
                    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':rhs if is_and else [],'term':{'kind':'yield','value':right if is_and else left}},{'id':no,'params':[],'body':[] if is_and else rhs,'term':{'kind':'yield','value':left if is_and else right}}]
                    blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':descriptor(result_type),'entry':entry,'args':[],'blocks':blocks});return out,result_type
                if lt!='bool': fail('UNSUPPORTED_FEATURE','source truthiness')
                rhs=[];right,rt=expression(right_node,rhs,scope,depth+1)
                if rt!='bool': fail('UNSUPPORTED_FEATURE','source logical operand')
                short=ident();constant=[{'op':'const','id':short,'type':{'kind':'bool'},'value':logical=='or'}]
                entry=ident();yes=ident();no=ident();out=ident();is_and=logical=='and'
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                        {'id':yes,'params':[],'body':rhs if is_and else constant,'term':{'kind':'yield','value':right if is_and else short}},
                        {'id':no,'params':[],'body':constant if is_and else rhs,'term':{'kind':'yield','value':short if is_and else right}}]
                blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return out,'bool'
            if language=='csharp' and operator in ('<<','>>','>>>'):
                left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1)
                if lt not in ('i32','i64') or rt!='i32': fail('UNSUPPORTED_FEATURE','C# shift operands')
                count=masked_shift_count(region,ident,right,32 if lt=='i32' else 64)
                return bit_shift(region,ident,left,count,lt,{'<<':'left','>>':'right','>>>':'unsignedRight'}[operator]),lt
            if language in ('rust','csharp','php','lua') and operator in ('&','|','^','~'):
                if operator=='~' and language!='lua' or operator=='^' and language=='lua': fail('UNSUPPORTED_FEATURE','source bitwise operator')
                left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1)
                if lt!=rt or lt not in ('i32','i64','u8','u16','u32','u64'): fail('UNSUPPORTED_FEATURE','source bitwise operands')
                if lt.startswith('u') and language=='rust': return bigint_bit_binary(region,ident,left,right,{'&':'and','|':'or','^':'xor'}[operator]),lt
                return bit_binary(region,ident,left,right,lt,{'&':'and','|':'or','^':'xor','~':'xor'}[operator]),lt
            if language=='lua' and operator in ('//','%'):
                left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1)
                if lt!='i64' or rt!='i64': fail('UNSUPPORTED_FEATURE','Lua division conversion')
                from .numeric_lower_v02 import floor_i64_divmod
                return floor_i64_divmod(region,ident,left,right,remainder=operator=='%'),'i64'
            if language=='lua' and operator in ('+','-','*'):
                left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1)
                if lt!='i64' or rt!='i64': fail('UNSUPPORTED_FEATURE','Lua arithmetic conversion')
                out=ident();region.append({'op':{'+':'add','-':'sub','*':'mul'}[operator],'id':out,'left':left,'right':right});return out,'i64'
            if language=='csharp' and operator=='+':
                left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1)
                if lt!='text' or rt!='text': fail('UNSUPPORTED_FEATURE','C# string conversion')
                empty=ident();a=ident();b=ident();out=ident();region.extend([{'op':'text','id':empty,'units':[]},{'op':'textOrElse','id':a,'text':left,'fallback':empty},{'op':'textOrElse','id':b,'text':right,'fallback':empty},{'op':'concat','id':out,'left':a,'right':b}]);return out,'text'
            if language=='php' and operator=='.':
                left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1)
                if lt!='bytes' or rt!='bytes': fail('UNSUPPORTED_FEATURE','PHP concatenation conversion')
                out=ident();region.append({'op':'bytesConcat','id':out,'left':left,'right':right});return out,'bytes'
            if language=='lua' and operator=='..':
                left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1)
                if lt not in ('bytes','i64') or rt not in ('bytes','i64'): fail('UNSUPPORTED_FEATURE','Lua concatenation conversion')
                left=lua_tostring(left,lt,region);right=lua_tostring(right,rt,region)
                out=ident();region.append({'op':'bytesConcat','id':out,'left':left,'right':right});return out,'bytes'
            if language=='kotlin' and operator in ('+','-','*'):
                left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1)
                if operator=='+' and lt=='text':
                    right=kotlin_to_text(right,rt,region);out=ident();region.append({'op':'concat','id':out,'left':left,'right':right});return out,'text'
                if lt!=rt or lt not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','Kotlin arithmetic type')
                out=ident();region.append({'op':{'+':'add','-':'sub','*':'mul'}[operator],'id':out,'left':left,'right':right});return out,lt
            if language=='lua' and operator in ('==','~=') and (left_node['type']=='nil' or right_node['type']=='nil'):
                operand=right_node if left_node['type']=='nil' else left_node
                value,t=expression(operand,region,scope,depth+1)
                if t in ('dynamic','luakey'):
                    out=ident();region.append({'op':'dynamicIs','id':out,'value':value,'type':{'kind':'text','nullable':True}})
                else:
                    out=ident();region.append({'op':'const','id':out,'type':{'kind':'bool'},'value':False})
                if operator=='~=':
                    inverse=ident();region.append({'op':'not','id':inverse,'value':out});out=inverse
                return out,'bool'
            if language=='lua' and operator in ('==','~='):
                left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1);out=lua_equal(left,lt,right,rt,region)
                if operator=='~=': inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
                return out,'bool'
            allowed=('===','!==','<','>','<=','>=') if language=='php' else ('==','!=','<','>','<=','>=')
            if operator not in allowed: fail('UNSUPPORTED_FEATURE','source operator')
            left,lt=expression(left_node,region,scope,depth+1);right,rt=expression(right_node,region,scope,depth+1)
            equality=operator in ('==','!=','===','!==')
            if language=='csharp' and equality and lt==rt=='text':
                left=csharp_nullable_text(left,region);right=csharp_nullable_text(right,region);out=ident();region.append({'op':'eq','id':out,'left':left,'right':right})
                if operator=='!=': inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
                return out,'bool'
            if language=='csharp' and {lt,rt}=={'i32','i64'}:
                left=source_convert(left,lt,'i64',region);right=source_convert(right,rt,'i64',region);lt=rt='i64'
            if language=='rust' and equality and lt==rt=='rustunit':
                out=ident();region.append({'op':'const','id':out,'type':{'kind':'bool'},'value':operator=='=='});return out,'bool'
            if language=='rust' and (lt.startswith('rustarray:') or rt.startswith('rustarray:')):
                if not equality or lt!=rt: fail('UNSUPPORTED_FEATURE','Rust array comparison')
                out=rust_array_equal(left,right,lt,region)
                if operator=='!=': inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
                return out,'bool'
            if language=='rust' and rust_nominal(lt) is not None: fail('UNSUPPORTED_FEATURE','Rust struct comparison trait')
            if lt!=rt or not equality and lt not in ('i32','i64') and not (language=='rust' and lt in ('rustusize','u8','u16','u32','u64')): fail('UNSUPPORTED_FEATURE','source comparison types')
            if operator in ('>','<='): left,right=right,left
            out=ident();region.append({'op':'eq' if equality else 'lt','id':out,'left':left,'right':right})
            if operator in ('!=','!==','<=','>='):
                inverted=ident();region.append({'op':'not','id':inverted,'value':out});out=inverted
            return out,'bool'
        if language=='rust' and kind=='call_expression' and field(node,'function')['type']=='field_expression':
            target=field(node,'function');receiver=field(target,'value');method=field(target,'field');name=text(method)
            operations={'wrapping_add':'add','wrapping_sub':'sub','wrapping_mul':'mul'}
            if name in ('wrapping_shl','wrapping_shr'):
                arguments=children(field(node,'arguments'))
                if len(arguments)!=1: fail('UNSUPPORTED_FEATURE','Rust wrapping shift arguments')
                left,lt=expression(receiver,region,scope,depth+1);right,rt=expression(arguments[0],region,scope,depth+1)
                if lt not in ('i32','i64','u8','u16','u32','u64') or rt!='u32': fail('UNSUPPORTED_FEATURE','Rust wrapping shift types')
                width=int(lt[1:]);modulus=ident();reduced=ident();count=ident();region.extend([{'op':'const','id':modulus,'type':{'kind':'bigint'},'value':str(width)},{'op':'mod','id':reduced,'left':right,'right':modulus},{'op':'bigintToIndex','id':count,'value':reduced}]);mode='left' if name=='wrapping_shl' else 'right'
                if lt.startswith('u'):
                    wide=ident();region.append({'op':'i32ToBigint','id':wide,'value':count});out=bigint_shift_dynamic(region,ident,left,wide,mode,reverse_negative=False)
                    return unsigned_normalize(region,out,lt) if mode=='left' else out,lt
                return bit_shift(region,ident,left,count,lt,mode),lt
            if name not in operations:
                if receiver['type'] not in ('identifier','self'): fail('UNSUPPORTED_FEATURE','Rust borrowed method receiver')
                obj,obj_type=expression(receiver,region,scope,depth+1)
                if obj_type.startswith('rustarray:') and name=='len':
                    if children(field(node,'arguments')): fail('UNSUPPORTED_FEATURE','Rust array len arguments')
                    length=ident();out=ident();region.extend([{'op':'arrayLength','id':length,'array':obj},{'op':'i32ToI64','id':out,'value':length}]);return out,'rustusize'
                if rust_nominal(obj_type) is None: fail('UNRESOLVED_BINDING','Rust method receiver')
                key=rust_nominal(obj_type)+'.'+name
                if name=='clone' and key not in functions and rust_nominal(obj_type) in rust_clone_classes:
                    if children(field(node,'arguments')): fail('UNSUPPORTED_FEATURE','Rust clone arguments')
                    result_kind='class:'+rust_nominal(obj_type);return rust_clone(obj,result_kind,region),result_kind
                if key not in functions: fail('UNRESOLVED_BINDING','Rust instance method')
                if rust_mutable_methods[key] and obj not in mutable_refs: fail('UNSUPPORTED_FEATURE','Rust mutable receiver')
                values=[(obj,('borrow_mut:' if rust_mutable_methods[key] else 'borrow:')+rust_nominal(obj_type))]
                for arg in children(field(node,'arguments')):
                    # The receiver stays borrowed while arguments are evaluated.
                    # Without borrow analysis, even an apparently read-only
                    # argument may invoke a nested mutable helper on it.
                    pending=[arg]
                    while pending:
                        part=pending.pop();pending.extend(children(part))
                        if part['type'] in ('identifier','self') and text(part)==text(receiver): fail('UNSUPPORTED_FEATURE','Rust receiver argument borrow')
                    value,kind=expression(arg,region,scope,depth+1)
                    if kind.startswith(('class:','rustarray:')): value=rust_copy(value,kind,region)
                    values.append((value,kind))
                fid,expected,returns=functions[key]
                if [t for _,t in values]!=expected: fail('INVALID_PROGRAM','Rust method signature')
                if returns=='rustunit': region.append({'op':'callUnit','callee':fid,'args':[value for value,_ in values]});return None,returns
                out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[value for value,_ in values]});return out,returns
            arguments=children(field(node,'arguments'))
            if len(arguments)!=1: fail('UNSUPPORTED_FEATURE','Rust intrinsic arguments')
            left,lt=expression(receiver,region,scope,depth+1);right,rt=expression(arguments[0],region,scope,depth+1)
            if lt!=rt or lt not in ('i32','i64','u8','u16','u32','u64'): fail('UNSUPPORTED_FEATURE','Rust intrinsic type')
            out=ident();region.append({'op':operations[name],'id':out,'left':left,'right':right})
            return unsigned_normalize(region,out,lt) if lt.startswith('u') else out,lt
        if language=='kotlin' and kind=='call_expression':
            parts=children(node)
            if len(parts)==2 and parts[0]['type']=='navigation_expression' and parts[1]['type']=='value_arguments':
                member=children(parts[0]);arguments=children(parts[1])
                if len(member)==2 and member[1]['type']=='identifier' and text(member[1])=='inv' and not arguments:
                    value,t=expression(member[0],region,scope,depth+1)
                    if t not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','Kotlin bitwise operand')
                    return bit_not(region,ident,value,t),t
        call_types={'csharp':'invocation_expression','kotlin':'call_expression','rust':'call_expression','php':'function_call_expression','lua':'function_call'}
        if kind==call_types[language]:
            if language=='lua':
                target=field(node,'name');name=text(target)
                if target['type']=='identifier' and name=='rawequal' and name not in functions and name not in scope:
                    arguments=children(field(node,'arguments'))
                    if len(arguments)!=2: fail('UNSUPPORTED_FEATURE','Lua rawequal arguments')
                    left,lt=expression(arguments[0],region,scope,depth+1);right,rt=expression(arguments[1],region,scope,depth+1)
                    return lua_equal(left,lt,right,rt,region),'bool'
                if target['type']=='identifier' and name=='rawlen' and name not in functions and name not in scope:
                    arguments=children(field(node,'arguments'))
                    if len(arguments)!=1: fail('UNSUPPORTED_FEATURE','Lua rawlen arguments')
                    value,t=expression(arguments[0],region,scope,depth+1)
                    if t not in ('bytes','luatable'): fail('UNSUPPORTED_FEATURE','Lua rawlen value')
                    return lua_length(value,t,region),'i64'
                if target['type']=='identifier' and name=='type' and name not in functions and name not in scope:
                    arguments=children(field(node,'arguments'))
                    if len(arguments)!=1: fail('UNSUPPORTED_FEATURE','Lua type arguments')
                    value,t=expression(arguments[0],region,scope,depth+1);return lua_type(value,t,region),'bytes'
                if target['type']=='identifier' and name in ('rawget','rawset') and name not in functions and name not in scope:
                    arguments=children(field(node,'arguments'));expected=2 if name=='rawget' else 3
                    if len(arguments)!=expected: fail('UNSUPPORTED_FEATURE','Lua raw table arguments')
                    obj,t=expression(arguments[0],region,scope,depth+1)
                    if t!='luatable': fail('UNSUPPORTED_FEATURE','Lua raw table receiver')
                    key,key_value=lua_key(arguments[1],region,scope,depth+1)
                    if name=='rawset':
                        value,t=expression(arguments[2],region,scope,depth+1);lua_table_store(obj,key,key_value,value,t,region,raw=True);return obj,'luatable'
                    exists=ident();region.append({'op':'dictContains','id':exists,'dict':obj,'key':key});return lua_raw_value(obj,key,exists,region),'dynamic'
                if target['type']=='identifier' and name=='setmetatable' and name not in functions and name not in scope:
                    arguments=children(field(node,'arguments'))
                    if len(arguments)!=2: fail('UNSUPPORTED_FEATURE','Lua setmetatable arguments')
                    obj,t=expression(arguments[0],region,scope,depth+1)
                    if t!='luatable': fail('UNSUPPORTED_FEATURE','Lua setmetatable receiver')
                    if arguments[1]['type'] not in ('nil','table_constructor'): fail('UNSUPPORTED_FEATURE','Lua metatable form')
                    hooks={}
                    for item in children(arguments[1]) if arguments[1]['type']=='table_constructor' else []:
                        if item['type']!='field' or len(children(item))!=2 or field(item,'name')['type']!='identifier': fail('UNSUPPORTED_FEATURE','Lua metatable field')
                        hook=text(field(item,'name'))
                        if hook not in ('__index','__newindex') or hook in hooks: fail('UNSUPPORTED_FEATURE','Lua metatable hook')
                        fallback,t=expression(field(item,'value'),region,scope,depth+1)
                        if t!='luatable': fail('UNSUPPORTED_FEATURE','Lua table metatable value')
                        hooks[hook]=fallback
                    for hook in ('__index','__newindex'):
                        meta=ident();present=ident();region.extend([{'op':'unicode','id':meta,'points':[ord(ch) for ch in 'm:'+hook[2:]]},{'op':'dictContains','id':present,'dict':obj,'key':meta},{'op':'if','condition':present,'then':[{'op':'dictDelete','dict':obj,'key':meta}],'else':[]}])
                        if hook in hooks:
                            boxed=ident();region.extend([{'op':'dynamicBox','id':boxed,'value':hooks[hook]},{'op':'dictSet','dict':obj,'key':meta,'value':boxed}])
                    return obj,'luatable'
                if target['type']=='identifier' and name=='tostring' and name not in functions and name not in scope:
                    arguments=children(field(node,'arguments'))
                    if len(arguments)!=1: fail('UNSUPPORTED_FEATURE','Lua tostring arguments')
                    arg=arguments[0]
                    if arg['type']=='nil':
                        out=ident();region.append({'op':'bytes','id':out,'units':[110,105,108]});return out,'bytes'
                    value,t=expression(arg,region,scope,depth+1);return lua_tostring(value,t,region),'bytes'
            if language=='php':
                target=field(node,'function');name=text(target)
                if target['type']=='name' and name.lower()=='strlen' and name.lower() not in functions:
                    args=children(field(node,'arguments'))
                    if len(args)!=1 or args[0]['type']!='argument' or len(children(args[0]))!=1: fail('UNSUPPORTED_FEATURE','PHP strlen arguments')
                    arg=children(args[0])[0]
                    if text(args[0]).strip()!=text(arg).strip(): fail('UNSUPPORTED_FEATURE','PHP strlen argument form')
                    value,t=expression(arg,region,scope,depth+1)
                    if t!='bytes': fail('UNSUPPORTED_FEATURE','PHP strlen conversion')
                    length=ident();out=ident();region.extend([{'op':'bytesLength','id':length,'text':value},{'op':'i32ToI64','id':out,'value':length}]);return out,'i64'
            if language=='csharp' and field(node,'function')['type']=='member_access_expression':
                target=field(node,'function');receiver,member=csharp_receiver(target,region,scope,depth+1);name=text(member)
                if not receiver[1].startswith('class:'): fail('UNSUPPORTED_FEATURE','C# method receiver')
                key=receiver[1][6:]+'.'+name
                if key not in functions: fail('UNRESOLVED_BINDING','C# instance method')
                values=[receiver]
                for arg in children(field(node,'arguments')):
                    nested=children(arg)
                    if arg['type']!='argument' or len(nested)!=1 or text(arg).strip()!=text(nested[0]).strip(): fail('UNSUPPORTED_FEATURE','C# method argument')
                    values.append(expression(nested[0],region,scope,depth+1))
                fid,expected,returns=functions[key]
                if len(values)!=len(expected): fail('INVALID_PROGRAM','C# method signature')
                values=[(source_convert(value,t,want,region),want) for (value,t),want in zip(values,expected)]
                out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[value for value,_ in values]});return out,returns
            if language=='kotlin':
                bits=children(node)
                if len(bits)==2 and bits[1]['type']=='value_arguments':
                    target=bits[0];arguments=children(bits[1]);receiver=None;method=None
                    if target['type']=='navigation_expression':
                        nav=children(target)
                        if len(nav)!=2 or nav[1]['type']!='identifier' or raw[nav[0]['end']:nav[1]['start']].decode('utf-8')!='.': fail('UNSUPPORTED_FEATURE','Kotlin method target')
                        receiver=expression(nav[0],region,scope,depth+1);method=text(nav[1])
                    elif target['type']=='identifier' and text(target) in class_specs:
                        name=text(target);values=[]
                        if name in scope: fail('UNSUPPORTED_FEATURE','Kotlin constructor shadowing')
                        for arg in arguments:
                            nested=children(arg)
                            if arg['type']!='value_argument' or len(nested)!=1 or text(arg).strip()!=text(nested[0]).strip(): fail('UNSUPPORTED_FEATURE','Kotlin constructor argument')
                            values.append(expression(nested[0],region,scope,depth+1))
                        fields=class_specs[name]
                        if [t for _,t in values]!=[t for _,t,_ in fields]: fail('INVALID_PROGRAM','Kotlin constructor signature')
                        out=ident();region.append({'op':'alloc','id':out,'class':class_ids[name],'fields':{field[0]:value[0] for field,value in zip(fields,values)}});return out,'class:'+name
                    if receiver is not None:
                        if method=='toString' and not arguments and receiver[1] in ('i32','i64','bool','text'): return kotlin_to_text(receiver[0],receiver[1],region),'text'
                        if method=='toLong' and not arguments and receiver[1] in ('i32','i64'):
                            if receiver[1]=='i64': return receiver
                            out=ident();region.append({'op':'i32ToI64','id':out,'value':receiver[0]});return out,'i64'
                        if method=='toInt' and not arguments and receiver[1] in ('i32','i64'):
                            if receiver[1]=='i32': return receiver
                            out=ident();region.append({'op':'i64ToI32','id':out,'value':receiver[0]});return out,'i32'
                        if not receiver[1].startswith('class:'): fail('INVALID_PROGRAM','Kotlin method receiver')
                        key=receiver[1][6:]+'.'+method
                        if key not in functions: fail('UNRESOLVED_BINDING','Kotlin method')
                        values=[receiver]
                        for arg in arguments:
                            nested=children(arg)
                            if arg['type']!='value_argument' or len(nested)!=1 or text(arg).strip()!=text(nested[0]).strip(): fail('UNSUPPORTED_FEATURE','Kotlin method argument')
                            values.append(expression(nested[0],region,scope,depth+1))
                        fid,expected,returns=functions[key]
                        if [t for _,t in values]!=expected: fail('INVALID_PROGRAM','Kotlin method signature')
                        out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[value for value,_ in values]});return out,returns
            if language=='kotlin':
                parts=children(node)
                if len(parts)!=2 or parts[0]['type']!='identifier' or parts[1]['type']!='value_arguments': fail('UNSUPPORTED_FEATURE','Kotlin call')
                target=parts[0];arguments=parts[1]
            else:
                target=field(node,'name' if language=='lua' else 'function');arguments=field(node,'arguments')
            if target['type'] not in ('identifier','name'): fail('UNSUPPORTED_FEATURE','dynamic call')
            name=text(target);key=name.lower() if language=='php' else name;parts=[]
            if language in ('kotlin','csharp') and '@this' in scope:
                receiver=scope['@this'];owner=receiver[1][6:];member=owner+'.'+name
                if any(field[0]==name for field in class_specs[owner]): fail('UNSUPPORTED_FEATURE','Kotlin callable property')
                if member in functions: key=member;parts.append(receiver)
            if name in scope or key not in functions: fail('UNRESOLVED_BINDING','source call target')
            fid,expected,returns=functions[key];borrowed=set()
            for arg in children(arguments):
                if arg['type'] in ('argument','value_argument'):
                    nested=children(arg)
                    if len(nested)!=1 or text(arg).strip()!=text(nested[0]).strip(): fail('UNSUPPORTED_FEATURE','source call argument form')
                    arg=nested[0]
                if language=='rust' and borrowed:
                    pending=[arg]
                    while pending:
                        node2=pending.pop();pending.extend(children(node2))
                        if node2['type']=='identifier' and text(node2) in borrowed: fail('UNSUPPORTED_FEATURE','Rust overlapping call borrow')
                if language=='rust' and arg['type']=='reference_expression':
                    target_ref=field(arg,'value');prefix=raw[arg['start']:target_ref['start']].decode('utf-8')
                    if target_ref['type']!='identifier' or prefix not in ('&','&mut ') or text(target_ref) not in scope: fail('UNSUPPORTED_FEATURE','Rust borrow argument')
                    name_ref=text(target_ref);value,kind=scope[name_ref]
                    if value in moved_refs: fail('UNSUPPORTED_FEATURE','Rust borrow after move')
                    if not kind.startswith('class:') or prefix=='&mut ' and value not in mutable_refs: fail('UNSUPPORTED_FEATURE','Rust borrow receiver')
                    borrowed.add(name_ref);parts.append((value,('borrow_mut:' if prefix=='&mut ' else 'borrow:')+kind[6:]));continue
                value,t=expression(arg,region,scope,depth+1)
                if language=='rust' and t.startswith('borrow_mut:'):
                    if arg['type']!='identifier': fail('UNSUPPORTED_FEATURE','Rust forwarded mutable borrow')
                    borrowed.add(text(arg))
                if language=='rust' and t.startswith(('class:','rustarray:')): value=rust_copy(value,t,region)
                parts.append((value,t))
            if len(parts)!=len(expected): fail('INVALID_PROGRAM','source call signature')
            if language=='csharp': parts=[(source_convert(value,t,want,region),want) for (value,t),want in zip(parts,expected)]
            if [t for _,t in parts]!=expected: fail('INVALID_PROGRAM','source call signature')
            if language=='rust' and returns=='rustunit': region.append({'op':'callUnit','callee':fid,'args':[x for x,_ in parts]});return None,returns
            out=ident();region.append({'op':'call','id':out,'callee':fid,'args':[x for x,_ in parts]});return out,returns
        fail('UNSUPPORTED_FEATURE','source expression')
    def return_region(node,scope,returns,depth=0,*,explicit=False,implicit=False):
        if depth>64: fail('RESOURCE_LIMIT','source control depth')
        k=node['type'];parts=children(node)
        if k in ('function_body','block','compound_statement','else_clause','else_statement','expression_statement','expression_list'):
            if k=='expression_statement' and language=='rust' and text(node).rstrip().endswith(';') and (not parts or parts[0]['type']!='return_expression'): fail('UNSUPPORTED_FEATURE','Rust discarded expression')
            if len(parts)!=1: fail('UNSUPPORTED_FEATURE','source body form')
            if k=='function_body' and language=='kotlin' and text(node).lstrip().startswith('='): implicit=True
            return return_region(parts[0],scope,returns,depth+1,explicit=explicit,implicit=implicit)
        if k in ('return_statement','return_expression'):
            if language=='rust' and returns=='rustunit' and not parts:
                return [{'op':'returnUnit'}]
            if len(parts)!=1: fail('UNSUPPORTED_FEATURE','source return form')
            return return_region(parts[0],scope,returns,depth+1,explicit=True,implicit=implicit)
        if k in ('if_statement','if_expression'):
            condition=field(node,'condition');region=[];value,t=expression(condition,region,scope)
            if t!='bool': fail('UNSUPPORTED_FEATURE','source truthiness')
            if language=='kotlin':
                bodies=[x for x in parts if x is not condition]
                if len(bodies)!=2: fail('UNSUPPORTED_FEATURE','Kotlin conditional')
                yes,no=bodies
            else:
                yes=field(node,'body' if language=='php' else 'consequence');no=field(node,'alternative')
            region.append({'op':'if','condition':value,'then':return_region(yes,dict(scope),returns,depth+1,explicit=explicit,implicit=implicit),'else':return_region(no,dict(scope),returns,depth+1,explicit=explicit,implicit=implicit)});return region
        if not explicit and not implicit and language!='rust': fail('UNSUPPORTED_FEATURE','explicit source return required')
        region=[]
        if language=='rust' and returns.startswith('rustarray:') and node['type']=='array_expression' and not children(node): value=rust_empty_array(returns,region);t=returns
        else: value,t=expression(node,region,scope)
        if language=='lua' and t in ('dynamic','luakey') and returns in ('i64','bool','bytes'):
            result=ident();region.append({'op':'dynamicUnbox','id':result,'value':value,'type':descriptor(returns)});value=result;t=returns
        if language=='csharp': value=source_convert(value,t,returns,region);t=returns
        if t!=returns: fail('INVALID_PROGRAM','source return type')
        if language=='rust' and t=='rustunit': region.append({'op':'returnUnit'});return region
        if language=='rust' and t.startswith(('class:','rustarray:')): value=rust_copy(value,t,region)
        region.append({'op':'return','value':value});return region
    def csharp_block(node,scope,mutable,returns,depth=0,*,loop=False):
        if depth>64 or node['type']!='block': fail('UNSUPPORTED_FEATURE','C# block form')
        region=[]
        for statement in children(node):
            kind=statement['type'];parts=children(statement)
            if kind=='local_declaration_statement':
                if loop or len(parts)!=1 or parts[0]['type']!='variable_declaration' or raw[statement['start']:parts[0]['start']].decode('utf-8').strip(): fail('UNSUPPORTED_FEATURE','C# local scope')
                declaration=parts[0];items=children(declaration);type_node=field(declaration,'type')
                if len(items)!=2 or items[1]['type']!='variable_declarator': fail('UNSUPPORTED_FEATURE','C# local declaration')
                variable=items[1];name_node=field(variable,'name');values=[x for x in children(variable) if x is not name_node]
                if len(values)!=1 or name_node['type']!='identifier' or raw[name_node['end']:values[0]['start']].decode('utf-8').strip()!='=': fail('UNSUPPORTED_FEATURE','C# local initializer')
                name=text(name_node);expected=check_type(type_node)
                if name in scope or name in functions: fail('UNSUPPORTED_FEATURE','C# local shadowing')
                value,t=expression(values[0],region,scope,depth+1)
                value=source_convert(value,t,expected,region);t=expected
                scope[name]=(value,t);mutable[name]=True
            elif kind=='expression_statement' and len(parts)==1 and parts[0]['type']=='assignment_expression':
                target=field(parts[0],'left');value_node=field(parts[0],'right');name=text(target);operator=raw[target['end']:value_node['start']].decode('utf-8').strip();receiver=None;field_name=None
                if target['type']=='member_access_expression':
                    receiver,member=csharp_receiver(target,region,scope,depth+1);field_name=text(member)
                elif target['type']=='identifier' and name not in scope and '@this' in scope: receiver=scope['@this'];field_name=name
                if receiver is not None:
                    fields=class_specs.get(receiver[1][6:],[]) if receiver[1].startswith('class:') else []
                    selected_field=[item for item in fields if item[0]==field_name]
                    if operator!='=' or len(selected_field)!=1: fail('UNSUPPORTED_FEATURE','C# field assignment')
                    value,t=expression(value_node,region,scope,depth+1)
                    value=source_convert(value,t,selected_field[0][1],region)
                    region.append({'op':'store','object':receiver[0],'field':field_name,'value':value});continue
                if target['type']!='identifier' or operator!='=' or name not in scope or not mutable.get(name,False): fail('UNSUPPORTED_FEATURE','C# local assignment')
                value,t=expression(value_node,region,scope,depth+1)
                value=source_convert(value,t,scope[name][1],region);scope[name]=(value,scope[name][1])
            elif kind=='while_statement':
                condition=field(statement,'condition');body_node=field(statement,'body')
                if body_node['type']!='block': fail('UNSUPPORTED_FEATURE','C# loop body')
                names=list(scope);state=[];inner={}
                for name in names:
                    value,t=scope[name];slot=ident();result=ident();state.append({'id':slot,'initial':value,'result':result});inner[name]=(slot,t)
                condition_region=[];test,t=expression(condition,condition_region,inner,depth+1)
                if t!='bool': fail('INVALID_PROGRAM','C# loop condition')
                body_scope=dict(inner);body=csharp_block(body_node,body_scope,dict(mutable),returns,depth+1,loop=True)
                region.append({'op':'loop','state':state,'condition':condition_region,'test':test,'body':body,'next':[body_scope[name][0] for name in names]})
                for name,item in zip(names,state): scope[name]=(item['result'],scope[name][1])
            elif kind=='return_statement' and not loop:
                if len(parts)!=1: fail('UNSUPPORTED_FEATURE','C# return form')
                value,t=expression(parts[0],region,scope,depth+1)
                value=source_convert(value,t,returns,region)
                region.append({'op':'return','value':value})
            else: fail('UNSUPPORTED_FEATURE','C# statement')
        return region
    def kotlin_block(node,scope,mutable,returns,depth=0,*,loop=False):
        if depth>64 or node['type']!='block': fail('UNSUPPORTED_FEATURE','Kotlin block form')
        region=[]
        for statement in children(node):
            kind=statement['type'];parts=children(statement)
            if kind=='property_declaration':
                if loop or len(parts)!=2 or parts[0]['type']!='variable_declaration': fail('UNSUPPORTED_FEATURE','Kotlin local scope')
                declaration=children(parts[0]);prefix=raw[statement['start']:parts[0]['start']].decode('utf-8').strip()
                if len(declaration)!=2 or [x['type'] for x in declaration]!=['identifier','user_type'] or prefix not in ('var','val') or raw[parts[0]['end']:parts[1]['start']].decode('utf-8').strip()!='=': fail('UNSUPPORTED_FEATURE','Kotlin local declaration')
                name=text(declaration[0]);expected=check_type(declaration[1])
                if name in scope or name in functions: fail('UNSUPPORTED_FEATURE','Kotlin local shadowing')
                value,t=expression(parts[1],region,scope,depth+1)
                if t!=expected: fail('UNSUPPORTED_FEATURE','Kotlin local conversion')
                scope[name]=(value,t);mutable[name]=prefix=='var'
            elif kind=='assignment':
                left=field(statement,'left');right=field(statement,'right');name=text(left)
                operator=raw[left['end']:right['start']].decode('utf-8').strip()
                receiver=None;field_name=None
                if left['type']=='navigation_expression':
                    nav=children(left)
                    if len(nav)!=2 or nav[1]['type']!='identifier' or raw[nav[0]['end']:nav[1]['start']].decode('utf-8')!='.': fail('UNSUPPORTED_FEATURE','Kotlin property assignment')
                    receiver=expression(nav[0],region,scope,depth+1);field_name=text(nav[1])
                elif left['type']=='identifier' and name not in scope and '@this' in scope:
                    receiver=scope['@this'];field_name=name
                if receiver is not None:
                    fields=class_specs.get(receiver[1][6:],[]) if receiver[1].startswith('class:') else []
                    selected_field=[item for item in fields if item[0]==field_name]
                    if operator!='=' or len(selected_field)!=1 or not selected_field[0][2]: fail('UNSUPPORTED_FEATURE','Kotlin mutable property assignment')
                    value,t=expression(right,region,scope,depth+1)
                    if t!=selected_field[0][1]: fail('INVALID_PROGRAM','Kotlin property assignment type')
                    region.append({'op':'store','object':receiver[0],'field':field_name,'value':value});continue
                if left['type']!='identifier' or operator not in ('=','+=','-=','*=') or name not in scope or not mutable.get(name,False): fail('UNSUPPORTED_FEATURE','Kotlin local assignment')
                value,t=expression(right,region,scope,depth+1)
                if t!=scope[name][1]: fail('UNSUPPORTED_FEATURE','Kotlin assignment conversion')
                if operator!='=':
                    if t not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','Kotlin compound assignment type')
                    result=ident();region.append({'op':{'+=':'add','-=':'sub','*=':'mul'}[operator],'id':result,'left':scope[name][0],'right':value});value=result
                scope[name]=(value,t)
            elif kind=='unary_expression':
                target=field(statement,'argument');name=text(target)
                before=raw[statement['start']:target['start']].decode('utf-8').strip();after=raw[target['end']:statement['end']].decode('utf-8').strip()
                if target['type']!='identifier' or (before,after) not in (('++',''),('--',''),('','++'),('','--')) or name not in scope or not mutable.get(name,False) or scope[name][1] not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','Kotlin local increment')
                one=ident();result=ident();region.append({'op':'const','id':one,'type':{'kind':scope[name][1]},'value':'1'});region.append({'op':'add' if '++' in (before,after) else 'sub','id':result,'left':scope[name][0],'right':one});scope[name]=(result,scope[name][1])
            elif kind=='while_statement':
                condition=field(statement,'condition');bodies=[x for x in parts if x is not condition]
                if len(bodies)!=1 or bodies[0]['type']!='block': fail('UNSUPPORTED_FEATURE','Kotlin loop body')
                names=list(scope);state=[];inner={}
                for name in names:
                    value,t=scope[name];slot=ident();result=ident();state.append({'id':slot,'initial':value,'result':result});inner[name]=(slot,t)
                condition_region=[];test,t=expression(condition,condition_region,inner,depth+1)
                if t!='bool': fail('INVALID_PROGRAM','Kotlin loop condition')
                body_node=bodies[0];body_items=children(body_node)
                if body_items and body_items[0]['type']=='if_expression':
                    guard=body_items[0];guard_parts=children(guard);guard_condition=field(guard,'condition')
                    arms=[x for x in guard_parts if x is not guard_condition]
                    if len(arms)==1 and arms[0]['type']=='block' and len(children(arms[0]))==1 and text(children(arms[0])[0])=='break':
                        guard_region=[];guard_value,gt=expression(guard_condition,guard_region,inner,depth+1)
                        if gt!='bool': fail('UNSUPPORTED_FEATURE','Kotlin loop break condition')
                        negated=ident();guard_region.append({'op':'not','id':negated,'value':guard_value});false_id=ident()
                        entry=ident();yes=ident();no=ident();result=ident()
                        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':test,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                                {'id':yes,'params':[],'body':guard_region,'term':{'kind':'yield','value':negated}},
                                {'id':no,'params':[],'body':[{'op':'const','id':false_id,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false_id}}]
                        blocks.sort(key=lambda b:b['id']);condition_region.append({'op':'cfg','id':result,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});test=result
                        body_node=dict(body_node);body_node['children']=body_node['children'][1:]
                body_scope=dict(inner);body=kotlin_block(body_node,body_scope,dict(mutable),returns,depth+1,loop=True)
                region.append({'op':'loop','state':state,'condition':condition_region,'test':test,'body':body,'next':[body_scope[name][0] for name in names]})
                for name,item in zip(names,state): scope[name]=(item['result'],scope[name][1])
            elif kind=='return_expression' and not loop:
                if len(parts)!=1: fail('UNSUPPORTED_FEATURE','Kotlin return form')
                value,t=expression(parts[0],region,scope,depth+1)
                if t!=returns: fail('UNSUPPORTED_FEATURE','Kotlin return conversion')
                region.append({'op':'return','value':value})
            else: fail('UNSUPPORTED_FEATURE','Kotlin statement')
        return region
    def rust_clone(value,kind,region):
        fields={}
        for name,field_type,_ in class_specs[kind[6:]]:
            loaded=ident();region.append({'op':'load','id':loaded,'object':value,'field':name})
            if field_type.startswith('class:'): loaded=rust_copy(loaded,field_type,region)
            fields[name]=loaded
        out=ident();region.append({'op':'alloc','id':out,'class':class_ids[kind[6:]],'fields':fields});return out
    def rust_copy(value,kind,region):
        if kind.startswith('rustarray:'):
            _,element,length=kind.split(':');size=ident();zero=ident();one=ident();out=ident();cursor=ident();final=ident();test=ident();item=ident();next_index=ident()
            region.extend([{'op':'const','id':size,'type':{'kind':'i32'},'value':length},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'arrayNew','id':out,'element':descriptor(element),'length':size},{'op':'loop','state':[{'id':cursor,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':cursor,'right':size}],'test':test,'body':[{'op':'arrayLoad','id':item,'array':value,'index':cursor},{'op':'arrayStore','array':out,'index':cursor,'value':item},{'op':'add','id':next_index,'left':cursor,'right':one}],'next':[next_index]}]);return out
        if not kind.startswith('class:'): return value
        if kind[6:] not in rust_copy_classes:
            if value in moved_refs: fail('UNSUPPORTED_FEATURE','Rust use after move')
            moved_refs.add(value)
            if kind not in move_wrappers:
                wrapper=ident();arg=ident();move_wrappers[kind]=wrapper
                move_definitions.append({'op':'function','id':wrapper,'params':[{'id':arg,'type':descriptor(kind)}],'returns':descriptor(kind),'body':[{'op':'return','value':arg}]})
            out=ident();region.append({'op':'call','id':out,'callee':move_wrappers[kind],'args':[value]});return out
        return rust_clone(value,kind,region)
    def rust_block(node,scope,mutable,returns,depth=0,*,loop=False):
        if depth>64 or node['type']!='block': fail('UNSUPPORTED_FEATURE','Rust block form')
        region=[];items=children(node)
        for index,statement in enumerate(items):
            kind=statement['type'];parts=children(statement)
            if kind=='let_declaration':
                if loop: fail('UNSUPPORTED_FEATURE','Rust loop local scope')
                target=field(statement,'pattern');type_nodes=[part['node'] for part in statement['children'] if part['field']=='type'];value_node=field(statement,'value');name=text(target)
                modifiers=[x for x in parts if x['type']=='mutable_specifier']
                if len(type_nodes)>1 or target['type']!='identifier' or len(modifiers)>1 or len(parts)!=2+len(type_nodes)+len(modifiers) or name in scope or name in functions: fail('UNSUPPORTED_FEATURE','Rust local declaration')
                if type_nodes and value_node['type']=='array_expression' and not children(value_node):
                    t=check_type(type_nodes[0])
                    if not t.startswith('rustarray:'): fail('UNSUPPORTED_FEATURE','Rust empty array type')
                    value=rust_empty_array(t,region)
                else: value,t=expression(value_node,region,scope,depth+1)
                if type_nodes and t!=check_type(type_nodes[0]): fail('UNSUPPORTED_FEATURE','Rust local conversion')
                if t=='rustunit': fail('UNSUPPORTED_FEATURE','Rust unit local')
                value=rust_copy(value,t,region);scope[name]=(value,t);mutable[name]=bool(modifiers)
                if mutable[name] and t.startswith('class:'): mutable_refs.add(value)
            elif kind=='expression_statement' and len(parts)==1 and parts[0]['type']=='assignment_expression':
                assignment=parts[0];target=field(assignment,'left');value_node=field(assignment,'right');name=text(target)
                operator=raw[target['end']:value_node['start']].decode('utf-8').strip()
                if target['type']=='unary_expression':
                    operands=children(target)
                    if len(operands)!=1 or operands[0]['type']!='identifier' or raw[target['start']:operands[0]['start']].decode('utf-8').strip()!='*' or operator!='=': fail('UNSUPPORTED_FEATURE','Rust mutable borrow target')
                    name=text(operands[0])
                    if name not in scope or not scope[name][1].startswith('rustmutborrow:'): fail('UNSUPPORTED_FEATURE','Rust mutable borrow target')
                    index,borrow_kind=scope[name];_,element,array_name=borrow_kind.split(':',2)
                    value,t=expression(value_node,region,scope,depth+1)
                    if t!=element or array_name not in scope: fail('UNSUPPORTED_FEATURE','Rust mutable borrow assignment type')
                    region.append({'op':'arrayStore','array':scope[array_name][0],'index':index,'value':value});continue
                if target['type']=='index_expression':
                    indices=children(target)
                    if len(indices)!=2 or indices[0]['type']!='identifier' or operator!='=' or not mutable.get(text(indices[0]),False): fail('UNSUPPORTED_FEATURE','Rust mutable array target')
                    value,t=expression(value_node,region,scope,depth+1);array,index,element=rust_array_location(target,region,scope,depth+1)
                    if t!=element: fail('INVALID_PROGRAM','Rust array assignment type')
                    region.append({'op':'arrayStore','array':array,'index':index,'value':value});continue
                if target['type']=='field_expression':
                    instance=field(target,'value');member=field(target,'field')
                    if instance['type'] not in ('identifier','self') or member['type']!='field_identifier' or operator!='=': fail('UNSUPPORTED_FEATURE','Rust field assignment')
                    value,t=expression(value_node,region,scope,depth+1)
                    obj,kind=expression(instance,region,scope,depth+1);fields=class_specs.get(rust_nominal(kind),[]);match=[f for f in fields if f[0]==text(member)]
                    if obj not in mutable_refs or len(match)!=1: fail('UNSUPPORTED_FEATURE','Rust mutable field')
                    if t!=match[0][1]: fail('INVALID_PROGRAM','Rust field assignment type')
                    if t.startswith('class:'): value=rust_copy(value,t,region)
                    region.append({'op':'store','object':obj,'field':text(member),'value':value});continue
                if target['type']!='identifier' or operator!='=' or name not in scope or not mutable.get(name,False): fail('UNSUPPORTED_FEATURE','Rust local assignment')
                value,t=expression(value_node,region,scope,depth+1)
                if t!=scope[name][1]: fail('UNSUPPORTED_FEATURE','Rust assignment conversion')
                value=rust_copy(value,t,region);scope[name]=(value,t)
                if t.startswith('class:'): mutable_refs.add(value)
            elif kind=='expression_statement' and len(parts)==1 and parts[0]['type']=='while_expression':
                statement=parts[0];condition=field(statement,'condition');body_node=field(statement,'body')
                if body_node['type']!='block': fail('UNSUPPORTED_FEATURE','Rust loop body')
                names=list(scope);state=[];inner={}
                for name in names:
                    value,t=scope[name];slot=ident();result=ident();state.append({'id':slot,'initial':value,'result':result});inner[name]=(slot,t)
                condition_region=[];test,t=expression(condition,condition_region,inner,depth+1)
                if t!='bool': fail('UNSUPPORTED_FEATURE','Rust loop condition')
                body_items=children(body_node)
                if body_items and body_items[0]['type']=='expression_statement' and len(children(body_items[0]))==1 and children(body_items[0])[0]['type']=='if_expression':
                    guard=children(body_items[0])[0];arms=children(guard)
                    if len(arms)==2:
                        guard_body=field(guard,'consequence');guard_parts=children(guard_body)
                        if guard_body['type']=='block' and len(guard_parts)==1 and guard_parts[0]['type']=='expression_statement' and len(children(guard_parts[0]))==1:
                            stop=children(guard_parts[0])[0]
                            if stop['type']=='break_expression' and text(stop)=='break':
                                guard_region=[];guard_value,gt=expression(field(guard,'condition'),guard_region,inner,depth+1)
                                if gt!='bool': fail('UNSUPPORTED_FEATURE','Rust loop break condition')
                                negated=ident();guard_region.append({'op':'not','id':negated,'value':guard_value});false_id=ident()
                                entry=ident();yes=ident();no=ident();result=ident()
                                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':test,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                                        {'id':yes,'params':[],'body':guard_region,'term':{'kind':'yield','value':negated}},
                                        {'id':no,'params':[],'body':[{'op':'const','id':false_id,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false_id}}]
                                blocks.sort(key=lambda b:b['id']);condition_region.append({'op':'cfg','id':result,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});test=result
                                body_node=dict(body_node);body_node['children']=body_node['children'][1:]
                body_scope=dict(inner);body=rust_block(body_node,body_scope,dict(mutable),returns,depth+1,loop=True)
                region.append({'op':'loop','state':state,'condition':condition_region,'test':test,'body':body,'next':[body_scope[name][0] for name in names]})
                for name,item in zip(names,state): scope[name]=(item['result'],scope[name][1])
            elif kind=='expression_statement' and len(parts)==1 and parts[0]['type']=='call_expression':
                expression(parts[0],region,scope,depth+1)
            elif kind=='expression_statement' and len(parts)==1 and parts[0]['type']=='return_expression' and not loop:
                if index!=len(items)-1: fail('UNSUPPORTED_FEATURE','Rust statements after return')
                region.extend(return_region(parts[0],scope,returns,depth+1))
            elif index==len(items)-1 and not loop and kind!='expression_statement':
                region.extend(return_region(statement,scope,returns,depth+1,implicit=True))
            else: fail('UNSUPPORTED_FEATURE','Rust statement')
        return region
    def lua_table_block(node,scope,returns):
        region=[]
        for statement in children(node):
            if statement['type']=='return_statement': region.extend(return_region(statement,scope,returns));continue
            if statement['type']=='function_call': expression(statement,region,scope);continue
            local=statement['type']=='variable_declaration'
            if local:
                bits=children(statement)
                if len(bits)!=1 or bits[0]['type']!='assignment_statement': fail('UNSUPPORTED_FEATURE','Lua local declaration')
                statement=bits[0]
            if statement['type']!='assignment_statement': fail('UNSUPPORTED_FEATURE','Lua table block statement')
            bits=children(statement)
            if len(bits)!=2 or bits[0]['type']!='variable_list' or bits[1]['type']!='expression_list': fail('UNSUPPORTED_FEATURE','Lua table assignment')
            lefts=children(bits[0]);rights=children(bits[1])
            if len(lefts)!=1 or len(rights)!=1: fail('UNSUPPORTED_FEATURE','Lua multiple assignment')
            left=lefts[0];right=rights[0]
            if left['type']=='identifier':
                name=text(left)
                if local and name in scope or not local and name not in scope: fail('UNSUPPORTED_FEATURE','Lua local shadowing or global assignment')
                value,kind=expression(right,region,scope)
                if name in scope and scope[name][1]!=kind: fail('UNSUPPORTED_FEATURE','Lua local type change')
                scope[name]=(value,kind)
            elif left['type'] in ('dot_index_expression','bracket_index_expression') and not local:
                target,name=lua_index(left);receiver,kind=expression(target,region,scope);receiver=lua_table_receiver(receiver,kind,region);key,key_value=lua_key(name,region,scope)
                value,t=expression(right,region,scope);lua_table_store(receiver,key,key_value,value,t,region)
            else: fail('UNSUPPORTED_FEATURE','Lua table assignment target')
        return region
    def php_object_block(node,scope,returns):
        region=[]
        for statement in children(node):
            parts=children(statement)
            if statement['type']=='return_statement': region.extend(return_region(statement,scope,returns));continue
            if statement['type']!='expression_statement' or len(parts)!=1 or parts[0]['type']!='assignment_expression': fail('UNSUPPORTED_FEATURE','PHP object block statement')
            left=field(parts[0],'left');right=field(parts[0],'right')
            if raw[left['end']:right['start']].decode('utf-8').strip()!='=': fail('UNSUPPORTED_FEATURE','PHP object assignment')
            if left['type']=='variable_name':
                name=text(left)
                if name=='$this': fail('UNSUPPORTED_FEATURE','PHP this assignment')
                value,kind=expression(right,region,scope)
                if name in scope and scope[name][1]!=kind: fail('UNSUPPORTED_FEATURE','PHP dynamic local type change')
                scope[name]=(value,kind)
            elif left['type']=='member_access_expression':
                target=field(left,'object');member=field(left,'name')
                if member['type']!='name' or raw[target['end']:member['start']].decode('utf-8').strip()!='->': fail('UNSUPPORTED_FEATURE','PHP property assignment')
                receiver,kind=expression(target,region,scope);fields=class_specs.get(kind[6:],[]) if kind.startswith('class:') else []
                match=[item for item in fields if item[0]==text(member)]
                if len(match)!=1: fail('UNRESOLVED_BINDING','PHP property assignment')
                value,t=expression(right,region,scope)
                if t!=match[0][1]: fail('INVALID_PROGRAM','PHP property type')
                region.append({'op':'store','object':receiver,'field':text(member),'value':value})
            else: fail('UNSUPPORTED_FEATURE','PHP assignment target')
        return region
    def dynamic_cfg(node,scope,returns):
        def convert(item,depth=0):
            if depth>64: fail('RESOURCE_LIMIT','source CFG depth')
            def loop_body(node):
                bodies=[part['node'] for part in node['children'] if part['field']=='body']
                if not bodies and language=='lua': return {'type':'block','children':[]}
                if len(bodies)!=1: fail('UNSUPPORTED_FEATURE','source loop body')
                return bodies[0]
            kind=item['type'];parts=children(item)
            if kind in ('block','compound_statement'): return {'kind':'sequence','items':[convert(x,depth+1) for x in parts]}
            if language=='php' and kind=='switch_statement':
                name='@php_switch_'+ident();block=field(item,'body');cases=[];default_seen=False
                if block['type']!='switch_block': fail('UNSUPPORTED_FEATURE','PHP switch body')
                for case in children(block):
                    if case['type'] not in ('case_statement','default_statement'): fail('UNSUPPORTED_FEATURE','PHP switch case')
                    test=field(case,'value') if case['type']=='case_statement' else None
                    if test is None:
                        if default_seen: fail('UNSUPPORTED_FEATURE','PHP duplicate switch default')
                        default_seen=True
                    if test is not None and (test['type'] not in ('integer','unary_op_expression') or not re.fullmatch(r'-?(?:0|[1-9][0-9]*)',text(test))): fail('UNSUPPORTED_FEATURE','PHP switch case conversion')
                    statements=[part for part in children(case) if part is not test];pending=list(statements)
                    while pending:
                        candidate=pending.pop()
                        if candidate['type']=='continue_statement': fail('UNSUPPORTED_FEATURE','PHP switch continue semantics')
                        pending.extend(children(candidate))
                    cases.append({'condition':None if test is None else {'synthetic':'switchEq','name':name,'case':test,'kind':'i64'},'body':{'kind':'sequence','items':[convert(part,depth+1) for part in statements]}})
                return {'kind':'sequence','items':[{'kind':'local','source':{'synthetic':'switchInit','name':name,'value':field(item,'condition'),'kind':'i64'}},{'kind':'switch','cases':cases,'dropNames':[name]}]}
            if language=='php' and kind=='try_statement':
                clauses=[x for x in parts if x['type']=='finally_clause']
                if len(clauses)!=1 or any(x['type'] not in ('compound_statement','finally_clause') for x in parts): fail('UNSUPPORTED_FEATURE','PHP CFG catch or try form')
                body=field(item,'body');cleanup=field(clauses[0],'body');pending=[body,cleanup];stateful=False
                while pending:
                    candidate=pending.pop()
                    if candidate['type'] in ('augmented_assignment_expression','update_expression'): fail('UNSUPPORTED_FEATURE','PHP CFG try assignment form')
                    if candidate['type']=='assignment_expression': stateful=True
                    pending.extend(children(candidate))
                return {'kind':'try','stateful':stateful,'body':convert(body,depth+1),'finally':convert(cleanup,depth+1)}
            if kind in ('else_statement','else_clause'):
                if len(parts)!=1: fail('UNSUPPORTED_FEATURE','source CFG else')
                return convert(parts[0],depth+1)
            if language=='lua' and kind=='for_statement':
                clause=field(item,'clause');body=loop_body(item)
                if clause['type']=='for_generic_clause':
                    pieces=children(clause)
                    if len(pieces)!=2 or pieces[0]['type']!='variable_list' or pieces[1]['type']!='expression_list' or body['type']!='block': fail('UNSUPPORTED_FEATURE','Lua generic for form')
                    names=children(pieces[0]);values=children(pieces[1])
                    if len(names) not in (1,2) or any(name['type']!='identifier' for name in names) or len(names)==2 and text(names[0])==text(names[1]) or len(values)!=1 or values[0]['type']!='function_call': fail('UNSUPPORTED_FEATURE','Lua ipairs bindings')
                    call=values[0];target=field(call,'name');args=children(field(call,'arguments'))
                    if target['type']!='identifier' or text(target) not in ('ipairs','pairs') or len(args)!=1: fail('UNSUPPORTED_FEATURE','Lua generic iterator')
                    if text(target)=='pairs':
                        if len(names)!=2: fail('UNSUPPORTED_FEATURE','Lua pairs bindings')
                        unused=text(names[0]);pending=[body]
                        while pending:
                            item=pending.pop();pending.extend(children(item))
                            if item['type']=='function_call':
                                callee=field(item,'name')
                                if callee['type']!='identifier' or text(callee) not in ('type','rawequal','rawget','rawlen','tostring') or text(callee) in functions: fail('UNSUPPORTED_FEATURE','Lua pairs body call')
                            if item['type']=='assignment_statement':
                                parts=children(item)
                                if len(parts)!=2 or parts[0]['type']!='variable_list' or any(x['type']!='identifier' for x in children(parts[0])): fail('UNSUPPORTED_FEATURE','Lua pairs table mutation')
                        uid=ident();meta={'index':unused,'value':text(names[1]),'counter':'@pairs_counter_'+uid,'table':'@pairs_table_'+uid,'element':'@pairs_element_'+uid,'user':'@pairs_user_'+uid,'source':args[0]}
                        init={'kind':'local','source':{'synthetic':'pairsInit','meta':meta}}
                        sync={'kind':'local','source':{'synthetic':'pairsSync','meta':meta}}
                        update={'kind':'local','source':{'synthetic':'pairsUpdate','meta':meta}}
                        cleanup={'kind':'local','source':{'synthetic':'pairsCleanup','meta':meta}}
                        filtered={'kind':'if','condition':{'synthetic':'pairsUser','meta':meta},'then':convert(body,depth+1),'else':{'kind':'sequence','items':[]}}
                        return {'kind':'sequence','items':[init,{'kind':'loop','condition':{'synthetic':'pairsCondition','meta':meta},'body':{'kind':'sequence','items':[sync,filtered]},'post':update},cleanup]}
                    uid=ident();meta={'index':text(names[0]),'value':text(names[1]) if len(names)==2 else '@ipairs_value_'+uid,'counter':'@ipairs_counter_'+uid,'table':'@ipairs_table_'+uid,'element':'@ipairs_element_'+uid,'source':args[0]}
                    init={'kind':'local','source':{'synthetic':'ipairsInit','meta':meta}}
                    sync={'kind':'local','source':{'synthetic':'ipairsSync','meta':meta}}
                    update={'kind':'local','source':{'synthetic':'ipairsUpdate','meta':meta}}
                    cleanup={'kind':'local','source':{'synthetic':'ipairsCleanup','meta':meta}}
                    return {'kind':'sequence','items':[init,{'kind':'loop','condition':{'synthetic':'ipairsCondition','meta':meta},'body':{'kind':'sequence','items':[sync,convert(body,depth+1)]},'post':update},cleanup]}
                if clause['type']!='for_numeric_clause' or body['type']!='block': fail('UNSUPPORTED_FEATURE','Lua numeric for form')
                name_node=field(clause,'name')
                if name_node['type']!='identifier' or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',text(name_node)): fail('UNSUPPORTED_FEATURE','Lua numeric for binding')
                steps=[part['node'] for part in clause['children'] if part['field']=='step']
                if len(steps)>1: fail('UNSUPPORTED_FEATURE','Lua numeric for step')
                uid=ident();meta={'name':text(name_node),'counter':'@for_counter_'+uid,'limit':'@for_limit_'+uid,'step':'@for_step_'+uid,'done':'@for_done_'+uid,'start':field(clause,'start'),'end':field(clause,'end'),'stepNode':steps[0] if steps else None}
                init={'kind':'local','source':{'synthetic':'forInit','meta':meta}}
                sync={'kind':'local','source':{'synthetic':'forSync','meta':meta}}
                update={'kind':'local','source':{'synthetic':'forUpdate','meta':meta}}
                cleanup={'kind':'local','source':{'synthetic':'forCleanup','meta':meta}}
                return {'kind':'sequence','items':[init,{'kind':'loop','condition':{'synthetic':'forCondition','meta':meta},'body':{'kind':'sequence','items':[sync,convert(body,depth+1)]},'post':update},cleanup]}
            if kind in ('while_statement','do_statement') and (kind!='do_statement' or language=='php'): return {'kind':'loop','condition':field(item,'condition'),'body':convert(loop_body(item),depth+1),'postTest':kind=='do_statement'}
            if language=='lua' and kind=='repeat_statement':
                body=loop_body(item);pending=[body]
                while pending:
                    candidate=pending.pop()
                    if candidate['type']=='variable_declaration': fail('UNSUPPORTED_FEATURE','Lua repeat local condition scope')
                    pending.extend(children(candidate))
                return {'kind':'loop','condition':{'synthetic':'repeatUntil','source':field(item,'condition')},'body':convert(body,depth+1),'postTest':True}
            if kind=='if_statement':
                alternatives=[x['node'] for x in item['children'] if x['field']=='alternative']
                if len(alternatives)>1: fail('UNSUPPORTED_FEATURE','source CFG branch')
                then=field(item,'body' if language=='php' else 'consequence')
                return {'kind':'if','condition':field(item,'condition'),'then':convert(then,depth+1),'else':convert(alternatives[0],depth+1) if alternatives else {'kind':'sequence','items':[]}}
            if kind in ('break_statement','continue_statement'):
                keyword='break' if kind=='break_statement' else 'continue'
                if language=='lua' and keyword=='continue' or language=='php' and not re.fullmatch(keyword+r'\s*;',text(item)): fail('UNSUPPORTED_FEATURE','source loop control')
                return {'kind':keyword}
            if kind=='return_statement': return {'kind':'return','source':item}
            if language=='php' and kind=='expression_statement' and len(parts)==1 and parts[0]['type']=='assignment_expression': return {'kind':'local','source':parts[0]}
            if language=='lua' and kind in ('assignment_statement','variable_declaration','function_call'): return {'kind':'local','source':item}
            fail('UNSUPPORTED_FEATURE','source CFG statement')
        record=convert(node)
        def leaf(item,local,depth):
            source=item['source']
            if source.get('synthetic')=='switchInit':
                region=[];value,t=expression(source['value'],region,local)
                if t!=source['kind']: fail('UNSUPPORTED_FEATURE','source switch selector type')
                local[source['name']]=(value,t);return region
            if item['kind']=='return': return return_region(source,local,returns,depth)
            if language=='lua' and 'synthetic' in source:
                meta=source['meta'];kind=source['synthetic'];region=[]
                if kind=='pairsInit':
                    if meta['index'] in local or meta['value'] in local or 'pairs' in local or 'pairs' in functions: fail('UNSUPPORTED_FEATURE','Lua pairs masking or shadowing')
                    table,t=expression(meta['source'],region,local)
                    if t!='luatable': fail('UNSUPPORTED_FEATURE','Lua pairs table')
                    zero=ident();null=ident();nil=ident();false=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':null,'type':{'kind':'text','nullable':True},'value':None},{'op':'dynamicBox','id':nil,'value':null},{'op':'const','id':false,'type':{'kind':'bool'},'value':False}])
                    local[meta['index']]=(nil,'luakey');local[meta['value']]=(nil,'dynamic');local[meta['counter']]=(zero,'i32');local[meta['table']]=(table,'luatable');local[meta['element']]=(nil,'dynamic');local[meta['user']]=(false,'bool');return region
                if kind=='pairsSync':
                    table=local[meta['table']][0];index=local[meta['counter']][0];key=ident();zero=ident();first=ident();marker=ident();key_marker=ident();is_meta=ident();is_key=ident();user=ident();prefix=ident();key_meta=ident()
                    region.extend([{'op':'dictKeyAt','id':key,'dict':table,'index':index},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'unicodeAt','id':first,'text':key,'index':zero},{'op':'unicode','id':marker,'points':[109]},{'op':'unicode','id':key_marker,'points':[107]},{'op':'unicodeEquals','id':is_meta,'left':first,'right':marker},{'op':'unicodeEquals','id':is_key,'left':first,'right':key_marker},{'op':'eq','id':user,'left':is_meta,'right':is_key},{'op':'unicode','id':prefix,'points':[107,58]},{'op':'unicodeConcat','id':key_meta,'left':prefix,'right':key}])
                    element=lua_raw_value(table,key,user,region);original=lua_raw_value(table,key_meta,user,region);local[meta['index']]=(original,'luakey');local[meta['element']]=(element,'dynamic');local[meta['value']]=(element,'dynamic');local[meta['user']]=(user,'bool');return region
                if kind=='pairsUpdate':
                    one=ident();value=ident();region.extend([{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'add','id':value,'left':local[meta['counter']][0],'right':one}]);local[meta['counter']]=(value,'i32');return region
                if kind=='pairsCleanup':
                    for name in ('index','value','counter','table','element','user'): local.pop(meta[name],None)
                    return region
                if kind=='ipairsInit':
                    if meta['index'] in local or meta['value'] in local or 'ipairs' in local or 'ipairs' in functions: fail('UNSUPPORTED_FEATURE','Lua ipairs masking or shadowing')
                    table,t=expression(meta['source'],region,local)
                    if t!='luatable': fail('UNSUPPORTED_FEATURE','Lua ipairs table')
                    one=ident();null=ident();nil=ident();region.extend([{'op':'const','id':one,'type':{'kind':'i64'},'value':'1'},{'op':'const','id':null,'type':{'kind':'text','nullable':True},'value':None},{'op':'dynamicBox','id':nil,'value':null}])
                    local[meta['index']]=(one,'i64');local[meta['value']]=(nil,'dynamic');local[meta['counter']]=(one,'i64');local[meta['table']]=(table,'luatable');local[meta['element']]=(nil,'dynamic');return region
                if kind=='ipairsSync': local[meta['index']]=local[meta['counter']];local[meta['value']]=local[meta['element']];return region
                if kind=='ipairsUpdate':
                    one=ident();value=ident();region.extend([{'op':'const','id':one,'type':{'kind':'i64'},'value':'1'},{'op':'add','id':value,'left':local[meta['counter']][0],'right':one}]);local[meta['counter']]=(value,'i64');return region
                if kind=='ipairsCleanup':
                    for name in ('index','value','counter','table','element'): local.pop(meta[name],None)
                    return region
                if kind=='forInit':
                    if meta['name'] in local: fail('UNSUPPORTED_FEATURE','Lua numeric for shadowing')
                    start,st=expression(meta['start'],region,local);end,et=expression(meta['end'],region,local)
                    if meta['stepNode'] is None:
                        step=ident();region.append({'op':'const','id':step,'type':{'kind':'i64'},'value':'1'});step_type='i64'
                    else: step,step_type=expression(meta['stepNode'],region,local)
                    if st!='i64' or et!='i64' or step_type!='i64': fail('UNSUPPORTED_FEATURE','Lua numeric for type')
                    zero=ident();is_zero=ident();done=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i64'},'value':'0'},{'op':'eq','id':is_zero,'left':step,'right':zero},{'op':'if','condition':is_zero,'then':[{'op':'throw','type':'lua.Error'}],'else':[]},{'op':'const','id':done,'type':{'kind':'bool'},'value':False}])
                    local[meta['name']]=(start,'i64');local[meta['counter']]=(start,'i64');local[meta['limit']]=(end,'i64');local[meta['step']]=(step,'i64');local[meta['done']]=(done,'bool')
                elif kind=='forSync': local[meta['name']]=local[meta['counter']]
                elif kind=='forCleanup':
                    for name in ('name','counter','limit','step','done'): local.pop(meta[name],None)
                elif kind=='forUpdate':
                    cursor=local[meta['counter']][0];step=local[meta['step']][0];zero=ident();maximum=ident();minimum=ident();positive=ident();high=ident();low=ident();positive_over=ident();negative_over=ident();overflow=ident();entry=ident();yes=ident();no=ident()
                    region.extend([{'op':'const','id':zero,'type':{'kind':'i64'},'value':'0'},{'op':'const','id':maximum,'type':{'kind':'i64'},'value':str((1<<63)-1)},{'op':'const','id':minimum,'type':{'kind':'i64'},'value':str(-(1<<63))},{'op':'lt','id':positive,'left':zero,'right':step},{'op':'sub','id':high,'left':maximum,'right':step},{'op':'sub','id':low,'left':minimum,'right':step},{'op':'lt','id':positive_over,'left':high,'right':cursor},{'op':'lt','id':negative_over,'left':cursor,'right':low}])
                    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':positive,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':positive_over}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':negative_over}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':overflow,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks})
                    entry=ident();yes=ident();no=ident();next_value=ident();incremented=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':overflow,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':cursor}},{'id':no,'params':[],'body':[{'op':'add','id':incremented,'left':cursor,'right':step}],'term':{'kind':'yield','value':incremented}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':next_value,'type':{'kind':'i64'},'entry':entry,'args':[],'blocks':blocks});local[meta['counter']]=(next_value,'i64');local[meta['done']]=(overflow,'bool')
                else: fail('UNSUPPORTED_FEATURE','Lua numeric for lowering')
                return region
            if language=='lua':
                wrapper={'type':'block','children':[{'field':None,'node':source}]}
                return lua_table_block(wrapper,local,returns)
            if language=='php' and class_specs:
                assignment={'type':'expression_statement','children':[{'field':None,'node':source}]}
                wrapper={'type':'compound_statement','children':[{'field':None,'node':assignment}]}
                return php_object_block(wrapper,local,returns)
            if language=='php':
                left=field(source,'left');right=field(source,'right')
                if left['type']!='variable_name' or raw[left['end']:right['start']].decode('utf-8').strip()!='=': fail('UNSUPPORTED_FEATURE','PHP local assignment')
            else:
                parts=children(source)
                if len(parts)!=2 or parts[0]['type']!='variable_list' or parts[1]['type']!='expression_list': fail('UNSUPPORTED_FEATURE','Lua assignment')
                lefts=children(parts[0]);rights=children(parts[1])
                if len(lefts)!=1 or len(rights)!=1 or lefts[0]['type']!='identifier': fail('UNSUPPORTED_FEATURE','Lua assignment binding')
                left,right=lefts[0],rights[0]
            name=text(left)
            if name not in local: fail('UNSUPPORTED_FEATURE','source CFG unbound assignment')
            region=[];value,t=expression(right,region,local,depth+1)
            if t!=local[name][1]: fail('UNSUPPORTED_FEATURE','source CFG assignment type')
            local[name]=(value,t);return region
        def condition(node,region,local):
            if node.get('synthetic')=='switchEq':
                left,t=local[node['name']];right,rt=expression(node['case'],region,local)
                if t!=node['kind'] or rt!=t: fail('UNSUPPORTED_FEATURE','source switch case conversion')
                value=ident();region.append({'op':'eq','id':value,'left':left,'right':right});return value,'bool'
            if language=='lua' and node.get('synthetic')=='repeatUntil':
                value,kind=expression(node['source'],region,local);truth=lua_truth(value,kind,region);result=ident();region.append({'op':'not','id':result,'value':truth});return result,'bool'
            if language=='lua' and node.get('synthetic')=='pairsUser': return local[node['meta']['user']]
            if language=='lua' and node.get('synthetic')=='pairsCondition':
                meta=node['meta'];length=ident();test=ident();region.extend([{'op':'dictLength','id':length,'dict':local[meta['table']][0]},{'op':'lt','id':test,'left':local[meta['counter']][0],'right':length}]);return test,'bool'
            if language=='lua' and node.get('synthetic')=='ipairsCondition':
                meta=node['meta'];key=lua_integer_key(local[meta['counter']][0],region);table,present=lua_follow(local[meta['table']][0],key,'index',region);element=lua_raw_value(table,key,present,region);local[meta['element']]=(element,'dynamic')
                nil=ident();test=ident();region.extend([{'op':'dynamicIs','id':nil,'value':element,'type':{'kind':'text','nullable':True}},{'op':'not','id':test,'value':nil}]);return test,'bool'
            if language=='lua' and node.get('synthetic')=='forCondition':
                meta=node['meta'];cursor=local[meta['counter']][0];limit=local[meta['limit']][0];step=local[meta['step']][0];done=local[meta['done']][0]
                zero=ident();positive=ident();past_up=ident();past_down=ident();within_up=ident();within_down=ident();active=ident();choice=ident();result=ident();entry=ident();yes=ident();no=ident()
                region.extend([{'op':'const','id':zero,'type':{'kind':'i64'},'value':'0'},{'op':'lt','id':positive,'left':zero,'right':step},{'op':'lt','id':past_up,'left':limit,'right':cursor},{'op':'lt','id':past_down,'left':cursor,'right':limit},{'op':'not','id':within_up,'value':past_up},{'op':'not','id':within_down,'value':past_down},{'op':'not','id':active,'value':done}])
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':positive,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':within_up}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':within_down}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':choice,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks})
                entry=ident();yes=ident();no=ident();false=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':active,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':choice}},{'id':no,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return result,'bool'
            value,kind=expression(node,region,local)
            return (lua_truth(value,kind,region),'bool') if language=='lua' else (value,kind)
        return lower_cfg(record,scope,ident=ident,expression=condition,leaf=leaf,descriptor=descriptor)
    def csharp_cfg(node,scope,mutable,returns):
        def convert(item,depth=0,nested=False):
            if depth>64: fail('RESOURCE_LIMIT','C# CFG depth')
            kind=item['type'];parts=children(item)
            if kind=='block': return {'kind':'sequence','items':[convert(x,depth+1,nested) for x in parts]}
            if kind=='switch_statement':
                name='@csharp_switch_'+ident();body=field(item,'body');cases=[];seen=set();default_seen=False;case_kind=None
                if body['type']!='switch_body': fail('UNSUPPORTED_FEATURE','C# CFG switch body')
                sections=children(body)
                for section_index,section in enumerate(sections):
                    if section['type']!='switch_section': fail('UNSUPPORTED_FEATURE','C# CFG switch section')
                    members=children(section);patterns=[x for x in members if x['type'] in ('constant_pattern','or_pattern')];guards=[x for x in members if x['type']=='when_clause'];statements=[x for x in members if x['type'] not in ('constant_pattern','or_pattern','when_clause')]
                    if len(guards)>1: fail('UNSUPPORTED_FEATURE','C# CFG switch guard')
                    guard_nodes=children(guards[0]) if guards else []
                    if guards and len(guard_nodes)!=1: fail('UNSUPPORTED_FEATURE','C# CFG switch guard')
                    guard=guard_nodes[0] if guard_nodes else None
                    if not statements and section_index+1==len(sections) or statements and statements[-1]['type'] not in ('break_statement','continue_statement','return_statement'): fail('UNSUPPORTED_FEATURE','C# CFG switch termination')
                    wrapped={'kind':'sequence','items':[convert(part,depth+1,True) for part in statements]}
                    if not patterns:
                        if default_seen or guard is not None or not re.match(r'default\s*:',text(section)): fail('UNSUPPORTED_FEATURE','C# CFG switch default')
                        default_seen=True;cases.append({'condition':None,'body':wrapped});continue
                    if re.search(r'\bdefault\s*:',text(section)): fail('UNSUPPORTED_FEATURE','C# CFG mixed default')
                    def pattern_labels(pattern):
                        if pattern['type']=='or_pattern':
                            values=pattern_labels(field(pattern,'left'))+pattern_labels(field(pattern,'right'))
                            if not re.fullmatch(r'\s*'+r'\s+or\s+'.join(re.escape(text(value)) for value in values)+r'\s*',text(pattern)): fail('UNSUPPORTED_FEATURE','C# CFG switch compound pattern')
                            return values
                        labels=children(pattern)
                        if pattern['type']!='constant_pattern' or len(labels)!=1: fail('UNSUPPORTED_FEATURE','C# CFG switch pattern')
                        return labels
                    labels=[label for pattern in patterns for label in pattern_labels(pattern)];group_end=len(cases)+len(labels)-1
                    for index,label in enumerate(labels):
                        raw_label=text(label)
                        if label['type']=='boolean_literal' and raw_label in ('true','false'): value=raw_label;label_kind='bool'
                        elif label['type'] in ('integer_literal','prefix_unary_expression') and len(raw_label)<=11 and re.fullmatch(r'-?(?:0|[1-9][0-9]*)',raw_label): value=int(raw_label);label_kind='i32'
                        else: fail('UNSUPPORTED_FEATURE','C# CFG switch pattern')
                        if case_kind is not None and case_kind!=label_kind: fail('UNSUPPORTED_FEATURE','C# CFG mixed switch types')
                        case_kind=label_kind
                        if value in seen: fail('UNSUPPORTED_FEATURE','C# CFG duplicate case')
                        seen.add(value);record={'condition':{'synthetic':'switchEq','name':name,'case':label,'kind':label_kind},'body':wrapped if index+1==len(labels) else {'kind':'sequence','items':[]}}
                        if guard is not None: record['guard']=guard;record['guardGroupEnd']=group_end
                        cases.append(record)
                return {'kind':'sequence','items':[{'kind':'local','source':{'synthetic':'switchInit','name':name,'value':field(item,'value'),'kind':case_kind}},{'kind':'switch','cases':cases,'dropNames':[name]}]}
            if kind=='try_statement':
                clauses=[x for x in parts if x['type']=='finally_clause']
                if len(clauses)!=1 or any(x['type'] not in ('block','finally_clause') for x in parts): fail('UNSUPPORTED_FEATURE','C# CFG catch or try form')
                cleanup=children(clauses[0])
                if len(cleanup)!=1 or cleanup[0]['type']!='block': fail('UNSUPPORTED_FEATURE','C# CFG finally')
                pending=[field(item,'body'),cleanup[0]];stateful=False
                while pending:
                    candidate=pending.pop()
                    if candidate['type'] in ('local_declaration_statement','postfix_unary_expression','prefix_unary_expression'): fail('UNSUPPORTED_FEATURE','C# CFG try local form')
                    if candidate['type']=='assignment_expression': stateful=True
                    pending.extend(children(candidate))
                pending=[cleanup[0]]
                while pending:
                    candidate=pending.pop()
                    if candidate['type'] in ('return_statement','break_statement','continue_statement'): fail('UNSUPPORTED_FEATURE','C# CFG finally control')
                    pending.extend(children(candidate))
                return {'kind':'try','stateful':stateful,'body':convert(field(item,'body'),depth+1,True),'finally':convert(cleanup[0],depth+1,True)}
            if kind in ('while_statement','do_statement'):
                body=field(item,'body')
                if body['type']!='block': fail('UNSUPPORTED_FEATURE','C# CFG loop body')
                return {'kind':'loop','condition':field(item,'condition'),'body':convert(body,depth+1,True),'postTest':kind=='do_statement'}
            if kind=='for_statement':
                def one(name):
                    values=[x['node'] for x in item['children'] if x['field']==name]
                    if len(values)>1: fail('UNSUPPORTED_FEATURE','C# CFG for field')
                    return values[0] if values else None
                condition=one('condition');body=one('body');init=one('initializer');update=one('update')
                if condition is None or body is None or body['type']!='block': fail('UNSUPPORTED_FEATURE','C# CFG for form')
                prefix=[];post={'kind':'sequence','items':[]}
                if init is not None:
                    if init['type']=='variable_declaration':
                        entries=children(init);declarators=[x for x in entries if x['type']=='variable_declarator']
                        if len(declarators)!=1: fail('UNSUPPORTED_FEATURE','C# CFG for declaration')
                        name=text(field(declarators[0],'name'));pending=[node]
                        while pending:
                            candidate=pending.pop()
                            if candidate is item: continue
                            if candidate['type']=='identifier' and text(candidate)==name: fail('UNSUPPORTED_FEATURE','C# CFG for local escape or shadowing')
                            pending.extend(children(candidate))
                        wrapper={'type':'local_declaration_statement','start':init['start'],'children':[{'field':None,'node':init}]}
                        prefix.append({'kind':'local','source':wrapper})
                    elif init['type']=='assignment_expression': prefix.append({'kind':'local','source':{'type':'expression_statement','children':[{'field':None,'node':init}]}})
                    else: fail('UNSUPPORTED_FEATURE','C# CFG for initializer')
                if update is not None:
                    if update['type']!='assignment_expression': fail('UNSUPPORTED_FEATURE','C# CFG for update')
                    post={'kind':'local','source':{'type':'expression_statement','children':[{'field':None,'node':update}]}}
                prefix.append({'kind':'loop','condition':condition,'body':convert(body,depth+1,True),'post':post})
                return {'kind':'sequence','items':prefix}
            if kind=='if_statement':
                alternatives=[x['node'] for x in item['children'] if x['field']=='alternative']
                if len(alternatives)>1: fail('UNSUPPORTED_FEATURE','C# CFG branch')
                return {'kind':'if','condition':field(item,'condition'),'then':convert(field(item,'consequence'),depth+1,True),'else':convert(alternatives[0],depth+1,True) if alternatives else {'kind':'sequence','items':[]}}
            if kind in ('break_statement','continue_statement'): return {'kind':'break' if kind=='break_statement' else 'continue'}
            if kind=='local_declaration_statement' and nested: fail('UNSUPPORTED_FEATURE','C# CFG nested declaration')
            if kind=='return_statement': return {'kind':'return','source':item}
            if kind in ('local_declaration_statement','expression_statement'): return {'kind':'local','source':item}
            fail('UNSUPPORTED_FEATURE','C# CFG statement')
        record=convert(node)
        def leaf(item,local,depth):
            source=item['source']
            if source.get('synthetic')=='switchInit':
                region=[];value,t=expression(source['value'],region,local)
                if t not in ('bool','i32') or source['kind'] is not None and t!=source['kind']: fail('UNSUPPORTED_FEATURE','C# CFG switch selector type')
                local[source['name']]=(value,t);return region
            wrapper={'type':'block','children':[{'field':None,'node':source}]}
            return csharp_block(wrapper,local,mutable,returns,depth)
        def condition(node,region,local):
            if node.get('synthetic')=='switchEq':
                left,t=local[node['name']];right,rt=expression(node['case'],region,local)
                if t!=node['kind'] or rt!=t: fail('UNSUPPORTED_FEATURE','C# CFG switch case conversion')
                value=ident();region.append({'op':'eq','id':value,'left':left,'right':right});return value,'bool'
            return expression(node,region,local)
        return lower_cfg(record,scope,ident=ident,expression=condition,leaf=leaf,descriptor=descriptor)
    def rust_cfg(node,scope,mutable,returns):
        def convert(item,depth=0,nested=False,implicit=False):
            if depth>64: fail('RESOURCE_LIMIT','Rust CFG depth')
            kind=item['type'];parts=children(item)
            if kind=='empty_statement': return {'kind':'sequence','items':[]}
            if kind=='block':
                return {'kind':'sequence','items':[convert(x,depth+1,nested,not nested and i==len(parts)-1) for i,x in enumerate(parts)]}
            if kind=='expression_statement' and len(parts)==1 and parts[0]['type'] in ('while_expression','loop_expression','for_expression','if_expression','break_expression','continue_expression','match_expression'):
                tail_value=implicit and parts[0]['type'] in ('if_expression','match_expression') and not text(item).rstrip().endswith(';')
                return convert(parts[0],depth+1,nested,tail_value)
            if kind=='match_expression':
                if implicit: return {'kind':'return','source':item}
                name='@rust_match_'+ident();body=field(item,'body');arms=children(body);cases=[];default_seen=False;bool_patterns=set();only_bool=True
                if body['type']!='match_block' or not arms: fail('UNSUPPORTED_FEATURE','Rust match body')
                for arm_index,arm in enumerate(arms):
                    if arm['type']!='match_arm' or any(part.get('field') not in ('pattern','value') for part in arm['children']): fail('UNSUPPORTED_FEATURE','Rust match arm')
                    pattern=field(arm,'pattern');value=field(arm,'value')
                    if pattern['type']!='match_pattern' or value['type']!='block': fail('UNSUPPORTED_FEATURE','Rust match form')
                    guards=[part['node'] for part in pattern['children'] if part.get('field')=='condition']
                    if len(guards)>1: fail('UNSUPPORTED_FEATURE','Rust match guard')
                    guard=guards[0] if guards else None
                    entries=[part['node'] for part in pattern['children'] if part.get('field')!='condition']
                    pattern_head=text(pattern) if guard is None else raw[pattern['start']:guard['start']].decode('utf-8')
                    if guard is not None:
                        match=re.fullmatch(r'(.*?)\s+if\s*',pattern_head,re.S)
                        if match is None: fail('UNSUPPORTED_FEATURE','Rust match guard form')
                        pattern_head=match.group(1);only_bool=False
                    if not entries and pattern_head.strip()=='_':
                        if guard is None:
                            if default_seen or arm_index+1!=len(arms): fail('UNSUPPORTED_FEATURE','Rust match wildcard order')
                            default_seen=True;labels=[None]
                        else: labels=['guardOnly']
                    else:
                        if len(entries)!=1: fail('UNSUPPORTED_FEATURE','Rust match pattern')
                        labels=children(entries[0]) if entries[0]['type']=='or_pattern' else entries
                        if not labels or any(label['type'] not in ('integer_literal','negative_literal','boolean_literal') for label in labels): fail('UNSUPPORTED_FEATURE','Rust match pattern')
                        pattern_text=r'\s*'+r'\s*\|\s*'.join(re.escape(text(label)) for label in labels)+r'\s*'
                        if not re.fullmatch(pattern_text,pattern_head): fail('UNSUPPORTED_FEATURE','Rust match compound pattern')
                        for label in labels:
                            if guard is None and label['type']=='boolean_literal' and text(label) in ('true','false'): bool_patterns.add(text(label))
                            else: only_bool=False
                    wrapped={'kind':'sequence','items':[convert(value,depth+1,True),{'kind':'switchExit'}]};group_end=len(cases)+len(labels)-1
                    for index,label in enumerate(labels):
                        condition=None if label is None else {'synthetic':'rustGuardOnly','guard':guard} if label=='guardOnly' else {'synthetic':'rustMatchEq','name':name,'case':label,'guard':None}
                        record={'condition':condition,'body':wrapped if index+1==len(labels) else {'kind':'sequence','items':[]}}
                        if guard is not None and label!='guardOnly': record['guard']={'synthetic':'rustGuardOnly','guard':guard};record['guardGroupEnd']=group_end
                        cases.append(record)
                exhaustive=not default_seen and only_bool and bool_patterns=={'true','false'}
                if not default_seen and not exhaustive: fail('UNSUPPORTED_FEATURE','Rust match exhaustiveness')
                operation={'kind':'switch','cases':cases,'dropNames':[name],'unlabeledBreak':False}
                if exhaustive: operation['exhaustiveLast']=len(cases)-1
                return {'kind':'sequence','items':[{'kind':'local','source':{'synthetic':'rustMatchInit','name':name,'value':field(item,'value'),'booleanOnly':exhaustive}},operation]}
            if kind=='while_expression':
                body=field(item,'body')
                if body['type']!='block': fail('UNSUPPORTED_FEATURE','Rust CFG loop body')
                return {'kind':'loop','condition':field(item,'condition'),'body':convert(body,depth+1,True)}
            if kind=='loop_expression':
                body=field(item,'body')
                if body['type']!='block': fail('UNSUPPORTED_FEATURE','Rust CFG loop body')
                return {'kind':'loop','condition':{'synthetic':'rustTrue'},'body':convert(body,depth+1,True)}
            if kind=='for_expression':
                pattern=field(item,'pattern');source=field(item,'value');body=field(item,'body');reverse=False;borrowed=None
                if source['type']=='reference_expression':
                    target=field(source,'value');prefix=raw[source['start']:target['start']].decode('utf-8')
                    if prefix not in ('&','&mut ') or target['type']!='identifier': fail('UNSUPPORTED_FEATURE','Rust borrowed array loop')
                    borrowed='mutable' if prefix=='&mut ' else 'shared'
                    array_name=text(target);pending=[body]
                    while pending:
                        candidate=pending.pop();pending.extend(children(candidate))
                        if candidate['type']=='call_expression': fail('UNSUPPORTED_FEATURE','Rust borrowed array loop call')
                        if borrowed=='mutable' and candidate['type']=='identifier' and text(candidate)==array_name: fail('UNSUPPORTED_FEATURE','Rust mutable array borrow access')
                        if candidate['type']=='assignment_expression':
                            assigned=field(candidate,'left')
                            if assigned['type']=='index_expression' or assigned['type']=='identifier' and text(assigned)==array_name: fail('UNSUPPORTED_FEATURE','Rust borrowed array loop mutation')
                    source=target
                if source['type']=='call_expression':
                    target=field(source,'function');arguments=children(field(source,'arguments'))
                    if target['type']=='field_expression' and text(field(target,'field'))=='rev' and not arguments:
                        source=field(target,'value');reverse=True
                        if source['type']=='parenthesized_expression' and len(children(source))==1: source=children(source)[0]
                bounds=children(source)
                pattern_mutable=False
                if pattern['type']=='mut_pattern':
                    pieces=children(pattern)
                    if len(pieces)!=2 or pieces[0]['type']!='mutable_specifier' or pieces[1]['type']!='identifier': fail('UNSUPPORTED_FEATURE','Rust range pattern')
                    pattern=pieces[1];pattern_mutable=True
                if pattern['type']!='identifier' or body['type']!='block': fail('UNSUPPORTED_FEATURE','Rust loop pattern')
                if source['type']!='range_expression':
                    if reverse: fail('UNSUPPORTED_FEATURE','Rust reversed iterator')
                    uid=ident();meta={'name':text(pattern),'counter':'@rust_array_for_counter_'+uid,'array':'@rust_array_for_array_'+uid,'limit':'@rust_array_for_limit_'+uid,'source':source,'mutable':pattern_mutable,'borrowed':borrowed}
                    init={'kind':'local','source':{'synthetic':'rustArrayForInit','meta':meta}}
                    sync={'kind':'local','source':{'synthetic':'rustArrayForSync','meta':meta}}
                    update={'kind':'local','source':{'synthetic':'rustArrayForUpdate','meta':meta}}
                    cleanup={'kind':'local','source':{'synthetic':'rustArrayForCleanup','meta':meta}}
                    return {'kind':'sequence','items':[init,{'kind':'loop','condition':{'synthetic':'rustArrayForCondition','meta':meta},'body':{'kind':'sequence','items':[sync,convert(body,depth+1,True)]},'post':update},cleanup]}
                if len(bounds)!=2: fail('UNSUPPORTED_FEATURE','Rust range loop')
                if borrowed: fail('UNSUPPORTED_FEATURE','Rust borrowed range loop')
                operator=raw[bounds[0]['end']:bounds[1]['start']].decode('utf-8').strip()
                if operator not in ('..','..='): fail('UNSUPPORTED_FEATURE','Rust range loop')
                uid=ident();meta={'name':text(pattern),'counter':'@rust_for_counter_'+uid,'limit':'@rust_for_limit_'+uid,'done':'@rust_for_done_'+uid,'start':bounds[0],'end':bounds[1],'inclusive':operator=='..=','mutable':pattern_mutable,'reverse':reverse}
                init={'kind':'local','source':{'synthetic':'rustForInit','meta':meta}}
                sync={'kind':'local','source':{'synthetic':'rustForSync','meta':meta}}
                update={'kind':'local','source':{'synthetic':'rustForUpdate','meta':meta}}
                cleanup={'kind':'local','source':{'synthetic':'rustForCleanup','meta':meta}}
                return {'kind':'sequence','items':[init,{'kind':'loop','condition':{'synthetic':'rustForCondition','meta':meta},'body':{'kind':'sequence','items':[sync,convert(body,depth+1,True)]},'post':update},cleanup]}
            if kind=='if_expression':
                if implicit and returns!='rustunit': return {'kind':'return','source':item}
                condition=field(item,'condition');consequence=field(item,'consequence')
                alternatives=[x['node'] for x in item['children'] if x['field']=='alternative']
                if len(alternatives)>1: fail('UNSUPPORTED_FEATURE','Rust CFG branch')
                other=alternatives[0] if alternatives else None
                if other is not None and other['type']=='else_clause':
                    items=children(other)
                    if len(items)!=1: fail('UNSUPPORTED_FEATURE','Rust CFG else')
                    other=items[0]
                return {'kind':'if','condition':condition,'then':convert(consequence,depth+1,True),'else':convert(other,depth+1,True) if other is not None else {'kind':'sequence','items':[]}}
            if kind in ('break_expression','continue_expression'):
                keyword='break' if kind=='break_expression' else 'continue'
                if text(item)!=keyword: fail('UNSUPPORTED_FEATURE','Rust labeled loop control')
                return {'kind':keyword}
            if kind=='let_declaration' and nested: fail('UNSUPPORTED_FEATURE','Rust CFG nested declaration')
            if kind=='expression_statement' and len(parts)==1 and parts[0]['type']=='return_expression': return {'kind':'return','source':item}
            if kind in ('let_declaration','expression_statement'): return {'kind':'local','source':item}
            if implicit: return {'kind':'return','source':item}
            fail('UNSUPPORTED_FEATURE','Rust CFG statement')
        record=convert(node)
        def refresh_mutable(local):
            for name,(value,kind) in local.items():
                if kind.startswith('borrow_mut:') or mutable.get(name,False) and kind.startswith('class:'): mutable_refs.add(value)
        def leaf(item,local,depth):
            source=item['source']
            if source.get('synthetic')=='rustMatchInit':
                refresh_mutable(local);region=[];value,t=expression(source['value'],region,local)
                if t not in ('bool','i32','i64') or source.get('booleanOnly') and t!='bool': fail('UNSUPPORTED_FEATURE','Rust match selector type')
                local[source['name']]=(value,t);return region
            if source.get('synthetic','').startswith('rustArrayFor'):
                meta=source['meta'];kind=source['synthetic'];region=[]
                if kind=='rustArrayForInit':
                    if meta['name'] in local or meta['name'] in functions: fail('UNSUPPORTED_FEATURE','Rust array loop shadowing')
                    if meta['borrowed']=='mutable' and not mutable.get(text(meta['source']),False): fail('UNSUPPORTED_FEATURE','Rust mutable array borrow')
                    array,t=expression(meta['source'],region,local)
                    if not t.startswith('rustarray:'): fail('UNSUPPORTED_FEATURE','Rust array loop source')
                    if not meta['borrowed']: array=rust_copy(array,t,region)
                    _,element,length=t.split(':');zero=ident();limit=ident();initial=ident();region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':limit,'type':{'kind':'i32'},'value':length},{'op':'const','id':initial,'type':descriptor(element),'value':False if element=='bool' else '0'}])
                    if meta['borrowed']=='mutable': local[meta['name']]=(zero,'rustmutborrow:'+element+':'+meta['array'])
                    else: local[meta['name']]=(initial,'rustborrowval:'+element if meta['borrowed'] else element)
                    local[meta['counter']]=(zero,'i32');local[meta['limit']]=(limit,'i32');local[meta['array']]=(array,t);mutable[meta['name']]=meta['mutable']
                elif kind=='rustArrayForSync':
                    array,t=local[meta['array']];element=t.split(':')[1]
                    if meta['borrowed']=='mutable': local[meta['name']]=(local[meta['counter']][0],'rustmutborrow:'+element+':'+meta['array'])
                    else:
                        value=ident();region.append({'op':'arrayLoad','id':value,'array':array,'index':local[meta['counter']][0]});local[meta['name']]=(value,'rustborrowval:'+element if meta['borrowed'] else element)
                elif kind=='rustArrayForUpdate':
                    one=ident();value=ident();region.extend([{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'add','id':value,'left':local[meta['counter']][0],'right':one}]);local[meta['counter']]=(value,'i32')
                elif kind=='rustArrayForCleanup':
                    for name in ('name','counter','limit','array'): local.pop(meta[name],None)
                    mutable.pop(meta['name'],None)
                else: fail('UNSUPPORTED_FEATURE','Rust array loop lowering')
                return region
            if source.get('synthetic','').startswith('rustFor'):
                meta=source['meta'];kind=source['synthetic'];region=[]
                if kind=='rustForInit':
                    if meta['name'] in local or meta['name'] in functions: fail('UNSUPPORTED_FEATURE','Rust range loop shadowing')
                    start,st=expression(meta['start'],region,local);end,et=expression(meta['end'],region,local)
                    def usize_literal(node,value,kind):
                        if kind!='i32' or node['type']!='integer_literal' or not re.fullmatch(r'(?:0|[1-9][0-9]*)',text(node)) or rust_usize_bits is None and int(text(node))>65535: fail('UNSUPPORTED_FEATURE','Rust usize range literal')
                        out=ident();region.append({'op':'i32ToI64','id':out,'value':value});return out,'rustusize'
                    if st=='rustusize' and et=='i32': end,et=usize_literal(meta['end'],end,et)
                    if et=='rustusize' and st=='i32': start,st=usize_literal(meta['start'],start,st)
                    if st!=et or st not in ('i32','i64','rustusize'): fail('UNSUPPORTED_FEATURE','Rust range loop type')
                    local[meta['name']]=(start,st);local[meta['counter']]=(end if meta['reverse'] else start,st);local[meta['limit']]=(start if meta['reverse'] else end,st);mutable[meta['name']]=meta['mutable']
                    if meta['inclusive']:
                        done=ident();region.append({'op':'const','id':done,'type':{'kind':'bool'},'value':False});local[meta['done']]=(done,'bool')
                elif kind=='rustForSync':
                    cursor,t=local[meta['counter']]
                    if meta['reverse'] and not meta['inclusive']:
                        one=ident();value=ident();region.extend([{'op':'const','id':one,'type':descriptor(t),'value':'1'},{'op':'sub','id':value,'left':cursor,'right':one}]);cursor=value
                    local[meta['name']]=(cursor,t)
                elif kind=='rustForUpdate':
                    cursor,t=local[meta['counter']];one=ident();value=ident();region.extend([{'op':'const','id':one,'type':descriptor(t),'value':'1'},{'op':'sub' if meta['reverse'] else 'add','id':value,'left':cursor,'right':one}]);local[meta['counter']]=(value,t)
                    if meta['inclusive']:
                        maximum=ident();overflow=ident();entry=ident();yes=ident();no=ident();selected=ident();boundary=-(1<<((32 if t=='i32' else 64)-1)) if meta['reverse'] else (1<<((32 if t=='i32' else 64)-1))-1;region.extend([{'op':'const','id':maximum,'type':descriptor(t),'value':str(boundary)},{'op':'eq','id':overflow,'left':cursor,'right':maximum}])
                        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':overflow,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':cursor}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':value}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':selected,'type':descriptor(t),'entry':entry,'args':[],'blocks':blocks});local[meta['counter']]=(selected,t);local[meta['done']]=(overflow,'bool')
                elif kind=='rustForCleanup':
                    for name in ('name','counter','limit'): local.pop(meta[name],None)
                    if meta['inclusive']: local.pop(meta['done'],None)
                    mutable.pop(meta['name'],None)
                else: fail('UNSUPPORTED_FEATURE','Rust range lowering')
                return region
            refresh_mutable(local);wrapper={'type':'block','children':[{'field':None,'node':item['source']}]}
            return rust_block(wrapper,local,mutable,returns,depth)
        def condition(node,region,local):
            if node.get('synthetic')=='rustGuardOnly':
                refresh_mutable(local);value,t=expression(node['guard'],region,local)
                if t!='bool': fail('UNSUPPORTED_FEATURE','Rust match guard type')
                return value,'bool'
            if node.get('synthetic')=='rustMatchEq':
                refresh_mutable(local);left,t=local[node['name']];right,rt=expression(node['case'],region,local)
                if t!=rt: fail('UNSUPPORTED_FEATURE','Rust match case type')
                value=ident();region.append({'op':'eq','id':value,'left':left,'right':right})
                if node.get('guard') is not None:
                    guarded=[];guard,gt=expression(node['guard'],guarded,local)
                    if gt!='bool': fail('UNSUPPORTED_FEATURE','Rust match guard type')
                    entry=ident();yes=ident();no=ident();false=ident();result=ident();blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':value,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':guarded,'term':{'kind':'yield','value':guard}},{'id':no,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});value=result
                return value,'bool'
            if node.get('synthetic')=='rustTrue':
                value=ident();region.append({'op':'const','id':value,'type':{'kind':'bool'},'value':True});return value,'bool'
            if node.get('synthetic')=='rustArrayForCondition':
                meta=node['meta'];value=ident();region.append({'op':'lt','id':value,'left':local[meta['counter']][0],'right':local[meta['limit']][0]});return value,'bool'
            if node.get('synthetic')=='rustForCondition':
                meta=node['meta'];value=ident()
                if not meta['inclusive']:
                    left=local[meta['limit']][0] if meta['reverse'] else local[meta['counter']][0];right=local[meta['counter']][0] if meta['reverse'] else local[meta['limit']][0]
                    region.append({'op':'lt','id':value,'left':left,'right':right});return value,'bool'
                left=local[meta['counter']][0] if meta['reverse'] else local[meta['limit']][0];right=local[meta['limit']][0] if meta['reverse'] else local[meta['counter']][0]
                past=ident();within=ident();active=ident();entry=ident();yes=ident();no=ident();false=ident();region.extend([{'op':'lt','id':past,'left':left,'right':right},{'op':'not','id':within,'value':past},{'op':'not','id':active,'value':local[meta['done']][0]}])
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':active,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':within}},{'id':no,'params':[],'body':[{'op':'const','id':false,'type':{'kind':'bool'},'value':False}],'term':{'kind':'yield','value':false}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':value,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return value,'bool'
            refresh_mutable(local);return expression(node,region,local)
        return lower_cfg(record,scope,ident=ident,expression=condition,leaf=leaf,descriptor=descriptor)
    def kotlin_cfg(node,scope,mutable,returns):
        def convert(item,depth=0,nested=False):
            if depth>64: fail('RESOURCE_LIMIT','Kotlin CFG depth')
            kind=item['type'];parts=children(item)
            if kind=='block': return {'kind':'sequence','items':[convert(x,depth+1,nested) for x in parts]}
            if kind=='when_expression':
                subjects=[part for part in parts if part['type']=='when_subject'];entries=[part for part in parts if part['type']=='when_entry']
                if len(subjects)>1 or len(subjects)+len(entries)!=len(parts) or subjects and len(children(subjects[0]))!=1: fail('UNSUPPORTED_FEATURE','Kotlin when subject')
                subject=children(subjects[0])[0] if subjects else None
                name='@kotlin_when_'+ident();cases=[];default_seen=False;bool_patterns=set();only_bool=True
                for entry in entries:
                    if default_seen: fail('UNSUPPORTED_FEATURE','Kotlin when default order')
                    labels=[part['node'] for part in entry['children'] if part['field']=='condition'];bodies=[part['node'] for part in entry['children'] if part['field'] is None]
                    if len(bodies)!=1 or bodies[0]['type'] not in ('block','assignment','return_expression','identifier') or bodies[0]['type']=='identifier' and text(bodies[0]) not in ('break','continue'): fail('UNSUPPORTED_FEATURE','Kotlin when body')
                    body={'kind':'sequence','items':[convert(bodies[0],depth+1,True),{'kind':'switchExit'}]}
                    if not labels:
                        if default_seen or not text(entry).lstrip().startswith('else'): fail('UNSUPPORTED_FEATURE','Kotlin when default')
                        default_seen=True;cases.append({'condition':None,'body':body});continue
                    for index,label in enumerate(labels):
                        if subject is not None and (label['type'] not in ('number_literal','boolean_literal','identifier','unary_expression') or label['type']=='identifier' and text(label) not in ('true','false') or label['type']=='unary_expression' and not re.fullmatch(r'-(?:0|[1-9][0-9]*)',text(label))): fail('UNSUPPORTED_FEATURE','Kotlin when pattern')
                        if text(label) in ('true','false'): bool_patterns.add(text(label))
                        else: only_bool=False
                        condition=label if subject is None else {'synthetic':'kotlinWhenEq','name':name,'case':label}
                        cases.append({'condition':condition,'body':body if index+1==len(labels) else {'kind':'sequence','items':[]}})
                exhaustive=subject is not None and not default_seen and only_bool and bool_patterns=={'true','false'}
                operation={'kind':'switch','cases':cases,'dropNames':[name] if subject is not None else [],'unlabeledBreak':False}
                if exhaustive: operation['exhaustiveLast']=len(cases)-1
                prefix=[] if subject is None else [{'kind':'local','source':{'synthetic':'kotlinWhenInit','name':name,'value':subject,'booleanOnly':exhaustive}}]
                return {'kind':'sequence','items':prefix+[operation]}
            if kind=='try_expression':
                if len(parts)!=2 or parts[0]['type']!='block' or parts[1]['type']!='finally_block': fail('UNSUPPORTED_FEATURE','Kotlin CFG catch or try form')
                cleanup=children(parts[1])
                if len(cleanup)!=1 or cleanup[0]['type']!='block': fail('UNSUPPORTED_FEATURE','Kotlin CFG finally')
                pending=[parts[0],cleanup[0]];stateful=False
                while pending:
                    candidate=pending.pop()
                    if candidate['type'] in ('property_declaration','unary_expression'): fail('UNSUPPORTED_FEATURE','Kotlin CFG try local form')
                    if candidate['type']=='assignment': stateful=True
                    pending.extend(children(candidate))
                return {'kind':'try','stateful':stateful,'body':convert(parts[0],depth+1,True),'finally':convert(cleanup[0],depth+1,True)}
            if kind in ('while_statement','do_while_statement'):
                condition=field(item,'condition');bodies=[x for x in parts if x is not condition]
                if len(bodies)!=1 or bodies[0]['type']!='block': fail('UNSUPPORTED_FEATURE','Kotlin CFG loop body')
                return {'kind':'loop','condition':condition,'body':convert(bodies[0],depth+1,True),'postTest':kind=='do_while_statement'}
            if kind=='if_expression':
                condition=field(item,'condition');arms=[x for x in parts if x is not condition]
                if len(arms) not in (1,2): fail('UNSUPPORTED_FEATURE','Kotlin CFG branch')
                return {'kind':'if','condition':condition,'then':convert(arms[0],depth+1,True),'else':convert(arms[1],depth+1,True) if len(arms)==2 else {'kind':'sequence','items':[]}}
            if kind=='identifier' and text(item) in ('break','continue'): return {'kind':text(item)}
            if kind=='property_declaration' and nested: fail('UNSUPPORTED_FEATURE','Kotlin CFG nested declaration')
            if kind=='return_expression': return {'kind':'return','source':item}
            if kind in ('property_declaration','assignment','unary_expression'): return {'kind':'local','source':item}
            fail('UNSUPPORTED_FEATURE','Kotlin CFG statement')
        record=convert(node)
        def leaf(item,local,depth):
            source=item['source']
            if source.get('synthetic')=='kotlinWhenInit':
                region=[];value,t=expression(source['value'],region,local)
                if t not in ('bool','i32','i64') or source.get('booleanOnly') and t!='bool': fail('UNSUPPORTED_FEATURE','Kotlin when subject type')
                local[source['name']]=(value,t);return region
            wrapper={'type':'block','children':[{'field':None,'node':source}]}
            return kotlin_block(wrapper,local,mutable,returns,depth)
        def condition(node,region,local):
            if node.get('synthetic')=='kotlinWhenEq':
                left,t=local[node['name']];right,rt=expression(node['case'],region,local)
                if t!=rt: fail('UNSUPPORTED_FEATURE','Kotlin when case type')
                value=ident();region.append({'op':'eq','id':value,'left':left,'right':right});return value,'bool'
            return expression(node,region,local)
        return lower_cfg(record,scope,ident=ident,expression=condition,leaf=leaf,descriptor=descriptor)
    definitions=[]
    for record in records:
        fid,kinds,returns=functions[record['key']];scope={};params=[]
        for (name,_),kind in zip(record['params'],kinds):
            value=ident();scope[name]=(value,kind);params.append({'id':value,'type':descriptor(kind)})
            if name=='@this' and record['receiverMutable'] or record['parameterMutable'].get(name,False) and kind.startswith('class:') or kind.startswith('borrow_mut:'): mutable_refs.add(value)
        body=record['body'];parts=children(body)
        if language=='rust' and body['type']=='block' and (len(parts)>1 or returns=='rustunit'):
            pending=[body];has_loop=False
            while pending:
                item=pending.pop()
                if item['type'] in ('while_expression','loop_expression','for_expression','match_expression') or item['type']=='if_expression' and returns=='rustunit' or item['type']=='expression_statement' and any(child['type']=='if_expression' for child in children(item)): has_loop=True;break
                pending.extend(children(item))
            rust_mutable={name:record['parameterMutable'].get(name,False) or name=='@this' and record['receiverMutable'] for name in scope}
            lowered=rust_cfg(body,scope,rust_mutable,returns) if has_loop else rust_block(body,scope,rust_mutable,returns)
        elif language=='kotlin' and body['type']=='function_body' and len(parts)==1 and parts[0]['type']=='block' and (len(children(parts[0]))>1 or any(item['type']=='when_expression' for item in children(parts[0]))):
            pending=[parts[0]];has_loop=False
            while pending:
                item=pending.pop()
                if item['type'] in ('while_statement','do_while_statement','try_expression','when_expression'): has_loop=True;break
                pending.extend(children(item))
            lowered=kotlin_cfg(parts[0],scope,{name:False for name in scope},returns) if has_loop else kotlin_block(parts[0],scope,{name:False for name in scope},returns)
        elif language=='csharp' and body['type']=='block' and (len(parts)>1 or record['constructor'] or any(item['type']=='switch_statement' for item in parts)):
            pending=[body];has_loop=False
            while pending:
                item=pending.pop()
                if item['type'] in ('while_statement','do_statement','for_statement','try_statement','switch_statement'): has_loop=True;break
                pending.extend(children(item))
            lowered=csharp_cfg(body,scope,{name:True for name in scope},returns) if has_loop else csharp_block(body,scope,{name:True for name in scope},returns)
        elif language=='lua' and body['type']=='block' and any(item['type'] in ('variable_declaration','while_statement','repeat_statement','if_statement','for_statement','function_call') for item in parts):
            pending=[body];has_control=False
            while pending:
                item=pending.pop()
                if item['type'] in ('while_statement','repeat_statement','if_statement','for_statement'): has_control=True;break
                pending.extend(children(item))
            lowered=dynamic_cfg(body,scope,returns) if has_control else lua_table_block(body,scope,returns)
        elif language=='php' and class_specs and body['type']=='compound_statement' and len(parts)>1 and all(x['type'] in ('expression_statement','return_statement') for x in parts):
            lowered=php_object_block(body,scope,returns)
        elif language in ('php','lua') and body['type'] in ('compound_statement','block'):
            pending=[body];has_loop=False
            while pending:
                item=pending.pop()
                if item['type'] in ('while_statement','repeat_statement') or language=='php' and item['type'] in ('do_statement','try_statement','if_statement','switch_statement'): has_loop=True;break
                pending.extend(children(item))
            lowered=dynamic_cfg(body,scope,returns) if has_loop else return_region(body,scope,returns)
        else: lowered=return_region(body,scope,returns)
        if record['constructor']: lowered.append({'op':'returnUnit'})
        if language=='rust' and returns=='rustunit':
            lowered.append({'op':'returnUnit'})
        checks=[]
        if language=='rust':
            for param,kind in zip(params,kinds):
                if kind in ('u8','u16','u32','u64'):
                    zero,limit,negative,inside,outside=(ident() for _ in range(5));checks.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'const','id':limit,'type':{'kind':'bigint'},'value':str(1 << int(kind[1:]))},{'op':'lt','id':negative,'left':param['id'],'right':zero},{'op':'if','condition':negative,'then':[{'op':'throw','type':'rust.InvalidInput'}],'else':[]},{'op':'lt','id':inside,'left':param['id'],'right':limit},{'op':'not','id':outside,'value':inside},{'op':'if','condition':outside,'then':[{'op':'throw','type':'rust.InvalidInput'}],'else':[]}])
        definitions.append({'op':'function','id':fid,'params':params,'returns':descriptor(returns),'body':checks+lowered})
    entry=selected[0];fid,kinds,returns=functions[entry['key']];inputs=[{'op':'input','id':ident(),'type':descriptor(t)} for t in kinds];out=ident();entry_setup=[]
    args=[]
    for item,kind in zip(inputs,kinds):
        value=item['id']
        if language=='rust' and kind.startswith('rustarray:'):
            length=ident();expected=ident();same=ident();different=ident();entry_setup.extend([{'op':'arrayLength','id':length,'array':value},{'op':'const','id':expected,'type':{'kind':'i32'},'value':kind.split(':')[2]},{'op':'eq','id':same,'left':length,'right':expected},{'op':'not','id':different,'value':same},{'op':'if','condition':different,'then':[{'op':'throw','type':'rust.InvalidArrayLength'}],'else':[]}]);value=rust_copy(value,kind,entry_setup)
        elif language=='rust' and kind.startswith('class:'): value=rust_copy(value,kind,entry_setup)
        args.append(value)
    call={'op':'callUnit','callee':fid,'args':args} if language=='rust' and returns=='rustunit' else {'op':'call','id':out,'callee':fid,'args':args}
    finish={'op':'returnUnit'} if language=='rust' and returns=='rustunit' else {'op':'return','value':out}
    return validate({'programId':program_id,'revision':revision,'entryName':entry['name'],'classes':sorted([{'id':class_ids[name],'name':name,'fields':[{'name':field,'type':descriptor(kind)} for field,kind,_ in sorted(fields)]} for name,fields in class_specs.items()],key=lambda item:item['id']),'instructions':definitions+move_definitions+inputs+entry_setup+[call,finish]})
