"""Clang-bound C/C++ scalar functions directly into experimental P/0.2.

This is a closed-world scalar and bounded-record subset. Unsupported arithmetic
and conversions are rejected; no 0.1 migration is activated by this importer.
"""
import json
import hashlib
import re
import secrets
import struct
import math
import shutil
import subprocess
from .codec import fail
from .float_lower_v02 import i64_to_f64, f64_to_i32_checked, f64_to_i64_checked, bigint_to_f64
from .numeric_lower_v02 import signed_i64_to_bigint
from .bitwise_lower_v02 import bit_not, bit_binary, bit_shift
from .schema_v02 import validate
from .lower_cfg_v02 import lower_cfg


def import_c(source,*,language='c',entry_name=None,program_id=None,clang=None,timeout=20,project_handles=False,nominal_namespace=None,aggregate_ownership=False,boxed_fields=None):
    if language not in ('c','cpp'): fail('UNSUPPORTED_FEATURE','C source language')
    if type(project_handles) is not bool: fail('INVALID_FORMAT','C project handle mode')
    if type(aggregate_ownership) is not bool or aggregate_ownership and not project_handles: fail('INVALID_FORMAT','C aggregate ownership policy')
    if nominal_namespace is not None:
        if not project_handles or not isinstance(nominal_namespace,str) or not nominal_namespace: fail('INVALID_FORMAT','C nominal namespace')
        try: namespace_size=len(nominal_namespace.encode('utf-8'))
        except UnicodeError: fail('INVALID_FORMAT','C nominal namespace')
        if namespace_size>4096: fail('INVALID_FORMAT','C nominal namespace')
    if boxed_fields is None: boxed_fields=[]
    if not isinstance(boxed_fields,list) or len(boxed_fields)>1000 or any(not isinstance(x,str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*',x) for x in boxed_fields) or boxed_fields!=sorted(set(boxed_fields)) or boxed_fields and nominal_namespace is None: fail('INVALID_FORMAT','C boxed field policy')
    forced_fields=set(boxed_fields)
    if not isinstance(source,str): fail('INVALID_FORMAT','C source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','C source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    if '#' in source: fail('UNSUPPORTED_FEATURE','preprocessor is not supported')
    executable=clang or shutil.which('clang')
    if not executable: fail('UNSUPPORTED_FEATURE','clang unavailable')
    try:
        result=subprocess.run([executable,'-target','x86_64-unknown-linux-gnu','-x','c' if language=='c' else 'c++','-nostdinc','-std=c2x' if language=='c' else '-std=c++23','-fsyntax-only','-Xclang','-ast-dump=json','-'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','clang deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','clang unavailable')
    if result.returncode: fail('INVALID_FORMAT','C compiler rejected source')
    if len(result.stdout)>32*1024*1024: fail('RESOURCE_LIMIT','clang AST size')
    try: tree=json.loads(result.stdout)
    except (ValueError,UnicodeError,RecursionError): fail('INVALID_FORMAT','clang AST')
    issued=set()
    def ident():
        while True:
            x=secrets.token_hex(16)
            if x!='0'*32 and x not in issued: issued.add(x);return x
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    def nominal_id(category,name):
        if nominal_namespace is None: return ident()
        value=hashlib.sha256(('C-P02\0'+nominal_namespace+'\0'+category+'\0'+name).encode('utf-8')).hexdigest()[:32]
        if value=='0'*32 or value in issued: fail('CONFLICT','C nominal identity')
        issued.add(value);return value
    revision=ident();mapping={'_Bool':'bool','bool':'bool','int':'i32','long':'i64','double':'f64','float':'f32','void':'unit'};definitions=[];signatures={};decls=[];by_name={};structs={};copy_assignments=set();cell_classes={}
    parameter_types={node['id']:[item.get('type',{}).get('qualType') for item in node.get('inner',[]) if item.get('kind')=='ParmVarDecl'] for node in tree.get('inner',[]) if node.get('kind')=='FunctionDecl' and 'id' in node}
    pending=[tree];addressed_fields=set()
    while pending:
        item=pending.pop();pending.extend(item.get('inner',[]))
        parts=item.get('inner',[])
        if item.get('kind')=='UnaryOperator' and item.get('opcode')=='&' and len(parts)==1 and parts[0].get('kind')=='MemberExpr': addressed_fields.add(parts[0].get('referencedMemberDecl'))
        if language=='cpp' and item.get('kind')=='VarDecl' and item.get('type',{}).get('qualType') in ('int &','long &','bool &','double &','float &') and len(parts)==1 and parts[0].get('kind')=='MemberExpr': addressed_fields.add(parts[0].get('referencedMemberDecl'))
        if language=='cpp' and item.get('kind')=='CallExpr' and parts:
            callee=parts[0].get('inner',[]);decl=callee[0].get('referencedDecl',{}).get('id') if len(callee)==1 else None
            for source,typ in zip(parts[1:],parameter_types.get(decl,[])):
                if typ in ('int &','long &','bool &','double &','float &') and source.get('kind')=='MemberExpr': addressed_fields.add(source.get('referencedMemberDecl'))
        typ=item.get('type',{}).get('qualType','');match=re.fullmatch(r'(int|long|_Bool|bool|double|float)\[(\d+)\]',typ)
        if match:
            length=int(match.group(2))
            if not 1<=length<=1000000: fail('RESOURCE_LIMIT','C array length')
            mapping[typ]='array:'+mapping[match.group(1)]+':'+str(length)
    scalar_references=False
    if language in ('c','cpp'):
        pending=[tree];cell_kinds=set()
        while pending:
            item=pending.pop();pending.extend(item.get('inner',[]))
            typ=item.get('type',{}).get('qualType')
            if typ in ('int *','long *','_Bool *','bool *','double *','float *'): cell_kinds.add({'int *':'i32','long *':'i64','_Bool *':'bool','bool *':'bool','double *':'f64','float *':'f32'}[typ])
            if language=='cpp' and typ in ('int &','long &','bool &','double &','float &'):
                scalar_references=True;cell_kinds.add({'int &':'i32','long &':'i64','bool &':'bool','double &':'f64','float &':'f32'}[typ])
        forced_kinds={};found_forced=set()
        for record in tree.get('inner',[]):
            if record.get('kind') not in ('RecordDecl','CXXRecordDecl') or not record.get('completeDefinition'): continue
            for member in record.get('inner',[]):
                key=str(record.get('name'))+'.'+str(member.get('name'))
                if key not in forced_fields: continue
                kind=mapping.get(member.get('type',{}).get('qualType'))
                if member.get('kind')!='FieldDecl' or kind not in ('bool','i32','i64','f32','f64'): fail('UNSUPPORTED_FEATURE','C boxed field type')
                forced_kinds[key]=kind;found_forced.add(key)
        if found_forced!=forced_fields: fail('UNRESOLVED_BINDING','C boxed field declaration')
        cell_kinds.update(forced_kinds.values())
        if scalar_references: cell_kinds.update(('i32','i64','bool','f32','f64'))
        for kind in sorted(cell_kinds): cell_classes[kind]=nominal_id('cell',kind)
        for typename,kind in (('int *','i32'),('long *','i64'),('_Bool *','bool'),('bool *','bool'),('double *','f64'),('float *','f32')):
            if kind in cell_classes: mapping[typename]='scalarptr:'+kind
        if language=='cpp':
            for typename,kind in (('int &','i32'),('long &','i64'),('bool &','bool'),('double &','f64'),('float &','f32')):
                if kind in cell_classes: mapping[typename]='scalarref:'+kind
    # Use one coherent pointer representation for a translation unit when it
    # declares scalar pointers alongside bounded local arrays.  Unsupported
    # combinations are rejected below rather than mixing pointer models.
    pending=[tree];has_scalar_pointer=False
    while pending:
        item=pending.pop();pending.extend(item.get('inner',[]));typ=item.get('type',{}).get('qualType','')
        if item.get('kind') in ('VarDecl','ParmVarDecl') and mapping.get(typ,'').startswith('scalarptr:'): has_scalar_pointer=True
        if item.get('kind')=='FunctionDecl' and re.match(r'^(?:int|long|_Bool|bool|double|float) \*\s*\(',typ): has_scalar_pointer=True
    array_pointer_mode=has_scalar_pointer
    if array_pointer_mode and scalar_references: fail('UNSUPPORTED_FEATURE','C++ array pointers with scalar references')
    frame_classes=[]
    # Only complete scalar C records and compiler-proven trivial C++ aggregates.
    for node in tree.get('inner',[]):
        if node.get('isImplicit') or node.get('kind') not in ('RecordDecl','CXXRecordDecl'): continue
        name=node.get('name');members=[item for item in node.get('inner',[]) if not item.get('isImplicit')]
        data=node.get('definitionData',{})
        if node.get('tagUsed')!='struct' or not node.get('completeDefinition') or not isinstance(name,str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name) or name in structs or not members or language=='cpp' and not (data.get('isAggregate') and data.get('isTrivial') and data.get('isTriviallyCopyable')): fail('UNSUPPORTED_FEATURE','C struct declaration')
        fields=[]
        for member in members:
            field_name=member.get('name');typ=member.get('type',{}).get('qualType')
            if member.get('kind')!='FieldDecl' or member.get('isBitfield') or member.get('inner') or not isinstance(field_name,str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',field_name) or typ not in mapping or mapping[typ] not in ('bool','i32','i64','f32','f64') and not mapping[typ].startswith(('struct:','array:')) or any(f[0]==field_name for f in fields): fail('UNSUPPORTED_FEATURE','C struct field')
            boxed=(member['id'] in addressed_fields or name+'.'+field_name in forced_fields) and mapping[typ] in ('bool','i32','i64','f32','f64')
            fields.append((field_name,mapping[typ],member['id'],boxed))
        kind='struct:'+name;structs[name]=(nominal_id('struct',name),fields);mapping['struct '+name]=kind
        mapping['struct '+name+' *']='ptr:'+name
        if language=='cpp':
            mapping[name]=kind
            mapping[name+' *']='ptr:'+name
            mapping[name+' &']='refalias:'+name;mapping['struct '+name+' &']='refalias:'+name
            for member in node.get('inner',[]):
                if member.get('kind')=='CXXMethodDecl' and member.get('isImplicit') and member.get('name')=='operator=' and member.get('type',{}).get('qualType') in (name+' &(const '+name+' &) noexcept',name+' &(const '+name+' &)'):
                    copy_assignments.add(member.get('id'))
    if project_handles and any(kind=='f32' or kind.startswith('array:f32:') for _,fields in structs.values() for _,kind,_,_ in fields): fail('UNSUPPORTED_FEATURE','C public float aggregate requires binary32 host contract')
    def descriptor(kind):
        if kind=='f32': return {'kind':'f64'}
        if kind.startswith('array:'): return {'kind':'array','element':descriptor(kind.split(':')[1]),'nullable':False}
        if kind.startswith('cellarray:'): return {'kind':'array','element':{'kind':'ref','nominal':cell_classes[kind.split(':')[1]],'nullable':True},'nullable':False}
        if array_pointer_mode and kind.startswith('scalarptr:'):
            return {'kind':'address','element':descriptor(kind.split(':',1)[1]),'nullable':True}
        if kind.startswith(('scalarptr:','scalarref:','cell:')):
            return {'kind':'ref','nominal':cell_classes[kind.split(':',1)[1]],'nullable':kind.startswith('scalarptr:')}
        return {'kind':'ref','nominal':structs[kind.split(':',1)[1]][0],'nullable':kind.startswith('ptr:')} if kind.startswith(('struct:','ptr:','refalias:')) else {'kind':kind}
    def is_pointer(kind): return kind.startswith(('ptr:','scalarptr:'))
    for node in tree.get('inner',[]):
        if node.get('isImplicit'): continue
        if node.get('kind') in ('RecordDecl','CXXRecordDecl'): continue
        if node.get('kind')!='FunctionDecl': fail('UNSUPPORTED_FEATURE','C top-level declaration')
        name=node.get('name');children=node.get('inner',[]);params=[x for x in children if x.get('kind')=='ParmVarDecl'];bodies=[x for x in children if x.get('kind')=='CompoundStmt']
        if not isinstance(name,str) or len(bodies)>1 or len(children)!=len(params)+len(bodies) or node.get('variadic') or node.get('storageClass') not in (None,'static','extern'): fail('UNSUPPORTED_FEATURE','C function declaration')
        function_type=node.get('type',{}).get('qualType','');match=re.fullmatch(r'(.+?)\s*\(.*\)',function_type)
        result_type=match.group(1).strip() if match else ''
        if result_type not in mapping: fail('UNSUPPORTED_FEATURE','C return type')
        try: kinds=[mapping[x['type']['qualType']] for x in params]
        except KeyError: fail('UNSUPPORTED_FEATURE','C parameter type')
        if 'unit' in kinds: fail('UNSUPPORTED_FEATURE','C unit parameter')
        if len(params)>64: fail('RESOURCE_LIMIT','C parameter count')
        decls.append((node,name,kinds,mapping[result_type]))
        if bodies:
            if name in by_name: fail('UNSUPPORTED_FEATURE','C duplicate definition or overload')
            fid=ident();by_name[name]=(fid,kinds,mapping[result_type]);definitions.append((node,params,bodies[0]))
    for node,name,kinds,returns in decls:
        if name not in by_name or by_name[name][1:]!=(kinds,returns): fail('UNRESOLVED_BINDING','C external function declaration')
        signatures[node['id']]=by_name[name]
    if not definitions or len(definitions)>1000: fail('RESOURCE_LIMIT','C function count')
    entries=[n for n,_,_ in definitions if n.get('storageClass')!='static' and (entry_name is None or n['name']==entry_name)]
    if len(entries)!=1: fail('UNSUPPORTED_FEATURE','choose one C entry')
    entry_signature=signatures[entries[0]['id']]
    def unsupported_entry(kind,*,result=False):
        if kind=='scalarptr:f32': return True
        if kind.startswith(('array:','refalias:','scalarref:')): return True
        if kind.startswith('struct:'): return not project_handles
        if kind.startswith('ptr:'): return not project_handles
        return kind.startswith('scalarptr:') and not project_handles
    if unsupported_entry(entry_signature[2],result=True) or any(unsupported_entry(t) for t in entry_signature[1]): fail('UNSUPPORTED_FEATURE','C struct, array, reference or pointer public ABI')
    public_pointer_structs={t[4:] for t in [*entry_signature[1],entry_signature[2]] if t.startswith('ptr:')}
    public_value_structs={t[7:] for t in [*entry_signature[1],entry_signature[2]] if t.startswith('struct:')}
    public_anchors={}
    def public_layout(name,seen=None):
        seen=set() if seen is None else seen
        if len(seen)>64: fail('RESOURCE_LIMIT','C public struct depth')
        if name in seen: fail('UNSUPPORTED_FEATURE','C recursive public struct layout')
        seen=seen|{name};complex_layout=False
        anchor=next((field for field,kind,_,boxed in structs[name][1] if kind in ('bool','i32','i64') and not boxed),None)
        # Aggregate-only wrappers have no direct scalar field. Their nested
        # objects are still traversed below, so a load checks the wrapper's
        # ownership/lifetime before probing each descendant's scalar anchor.
        public_anchors[name]=anchor
        for _,kind,_,boxed in structs[name][1]:
            if kind in ('bool','i32','i64','f64'): complex_layout |= boxed
            elif kind.startswith('struct:') and not boxed: public_layout(kind[7:],seen);complex_layout=True
            else: fail('UNSUPPORTED_FEATURE','C public struct field layout')
        return complex_layout
    for name in public_pointer_structs | public_value_structs: public_layout(name)
    def public_subobjects(name):
        result=[]
        for _,kind,_,boxed in structs[name][1]:
            if boxed: result.append(('cell',kind))
            elif kind.startswith('struct:'):
                result.append(('struct',kind[7:]));result.extend(public_subobjects(kind[7:]))
        return result
    roots=[t.split(':',1)[1] for t in entry_signature[1] if t.startswith(('ptr:','struct:'))]
    # Without the explicit ownership profile, retain the conservative limits.
    # The shared-project runtimes can validate object identity across multiple
    # roots, including distinct subobjects with the same nominal type.
    if not aggregate_ownership:
        if len(roots)>1 and any(public_layout(name) for name in roots): fail('UNSUPPORTED_FEATURE','C public aggregate ownership across inputs')
        for name in public_pointer_structs | public_value_structs:
            subobjects=public_subobjects(name)
            if len(subobjects)!=len(set(subobjects)): fail('UNSUPPORTED_FEATURE','C public aggregate repeated subobject type')
    def probe_public(name,obj,region):
        if public_anchors[name] is not None:
            probe=ident();region.append({'op':'addressFromField','id':probe,'object':obj,'field':public_anchors[name]})
        else:
            # Loading a direct double field checks wrapper lifetime even when
            # no integer field can supply an addressable anchor.
            direct=next((field for field,kind,_,boxed in structs[name][1] if kind=='f64' and not boxed),None)
            if direct is not None:
                probe=ident();region.append({'op':'load','id':probe,'object':obj,'field':direct})
        for field,kind,_,boxed in structs[name][1]:
            if boxed:
                cell=ident();probe=ident();region.extend([{'op':'load','id':cell,'object':obj,'field':field},{'op':'addressFromField','id':probe,'object':cell,'field':'value'}])
            elif kind.startswith('struct:'):
                child=ident();region.append({'op':'load','id':child,'object':obj,'field':field});probe_public(kind[7:],child,region)
    if not aggregate_ownership and any(public_layout(name) for name in public_pointer_structs): fail('UNSUPPORTED_FEATURE','C public aggregate pointer requires ownership contract')
    if entry_signature[2].startswith('scalarptr:') and any(public_layout(name) for name in public_pointer_structs): fail('UNSUPPORTED_FEATURE','C escaping public subobject address')
    functions=[];pointer_wrappers={};pointer_definitions=[]
    for node,parameters,body in definitions:
        fid,kinds,returns=signatures[node['id']];scope={};params=[]
        if is_pointer(returns) and not (array_pointer_mode and returns.startswith('scalarptr:') or project_handles and returns.startswith('ptr:') and returns[4:] in public_pointer_structs) or returns.startswith(('array:','refalias:','scalarref:')) or any(t.startswith('array:') for t in kinds): fail('UNSUPPORTED_FEATURE','C array, reference or pointer return ABI')
        if returns.startswith('ptr:'):
            # Returned struct addresses may only forward an input pointer or
            # null.  Local/subobject addresses require a distinct lifetime ABI.
            pointer_params={param['id'] for param,kind in zip(parameters,kinds) if kind==returns}
            pending_returns=[body]
            while pending_returns:
                item=pending_returns.pop();pending_returns.extend(item.get('inner',[]))
                if item.get('kind')!='ReturnStmt': continue
                values=item.get('inner',[])
                if len(values)!=1: fail('UNSUPPORTED_FEATURE','C struct pointer return')
                value=values[0]
                while value.get('kind') in ('ParenExpr','ImplicitCastExpr') and value.get('castKind')!='NullToPointer' and len(value.get('inner',[]))==1: value=value['inner'][0]
                if value.get('castKind')=='NullToPointer': continue
                if value.get('kind')!='DeclRefExpr' or value.get('referencedDecl',{}).get('id') not in pointer_params: fail('UNSUPPORTED_FEATURE','C escaping struct pointer return')
        frame_locals={item['id'] for stmt in body.get('inner',[]) if stmt.get('kind')=='DeclStmt' for item in stmt.get('inner',[]) if item.get('kind')=='VarDecl'}
        frame_locals.update(param['id'] for param,t in zip(parameters,kinds) if t.startswith('struct:'))
        frame_locals.update(param['id'] for param,t in zip(parameters,kinds) if t in cell_classes)
        addressed=set();addressed_arrays=set();pending=[body]
        if scalar_references:
            addressed.update(param['id'] for param,t in zip(parameters,kinds) if t in ('i32','i64','bool','f32','f64'))
            for stmt in body.get('inner',[]):
                if stmt.get('kind')=='DeclStmt': addressed.update(item['id'] for item in stmt.get('inner',[]) if mapping.get(item.get('type',{}).get('qualType')) in ('i32','i64','bool','f32','f64'))
        def address_array_element(node):
            subs=node.get('inner',[]) if node.get('kind')=='ArraySubscriptExpr' else [];base=subs[0] if subs else {};parts=base.get('inner',[])
            if base.get('castKind')=='ArrayToPointerDecay' and len(parts)==1 and parts[0].get('kind')=='DeclRefExpr':
                ref=parts[0].get('referencedDecl',{}).get('id')
                if ref in frame_locals: addressed_arrays.add(ref)
        while pending:
            item=pending.pop();pending.extend(item.get('inner',[]));children=item.get('inner',[])
            if item.get('kind')=='UnaryOperator' and item.get('opcode')=='&' and len(children)==1 and children[0].get('kind')=='DeclRefExpr':
                ref=children[0].get('referencedDecl',{}).get('id');typ=mapping.get(children[0].get('type',{}).get('qualType'))
                if ref in frame_locals and typ in cell_classes: addressed.add(ref)
            if not array_pointer_mode and item.get('kind')=='UnaryOperator' and item.get('opcode')=='&' and len(children)==1 and children[0].get('kind')=='ArraySubscriptExpr':
                address_array_element(children[0])
            if language=='cpp' and item.get('kind')=='VarDecl' and mapping.get(item.get('type',{}).get('qualType'),'').startswith('scalarref:') and len(children)==1: address_array_element(children[0])
            if language=='cpp' and item.get('kind')=='CallExpr' and children:
                callee=children[0].get('inner',[]);decl=callee[0].get('referencedDecl',{}).get('id') if len(callee)==1 else None
                for source,typ in zip(children[1:],parameter_types.get(decl,[])):
                    if mapping.get(typ,'').startswith('scalarref:'): address_array_element(source)
        prelude=[];frame_id=None;frame_fields={}
        if array_pointer_mode:
            for stmt in body.get('inner',[]):
                if stmt.get('kind')!='DeclStmt': continue
                for item in stmt.get('inner',[]):
                    kind=mapping.get(item.get('type',{}).get('qualType'),'')
                    if item.get('kind')=='VarDecl' and kind.startswith(('array:','struct:')):
                        frame_fields[item['id']]=('a'+str(len(frame_fields)),kind)
                    elif item.get('id') in addressed and kind in cell_classes:
                        frame_fields[item['id']]=('a'+str(len(frame_fields)),'cell:'+kind)
            for param,kind in zip(parameters,kinds):
                if param['id'] in addressed and kind in cell_classes:
                    frame_fields[param['id']]=('a'+str(len(frame_fields)),'cell:'+kind)
                elif kind.startswith('struct:'):
                    frame_fields[param['id']]=('a'+str(len(frame_fields)),kind)
            if frame_fields:
                frame_class=ident();frame_id=ident();fields=[];values={}
                for name,kind in frame_fields.values():
                    t=descriptor(kind);t['nullable']=True;fields.append({'name':name,'type':t});zero=ident();prelude.append({'op':'const','id':zero,'type':t,'value':None});values[name]=zero
                frame_classes.append({'id':frame_class,'fields':sorted(fields,key=lambda f:f['name'])});prelude.append({'op':'alloc','id':frame_id,'class':frame_class,'fields':values})
        for param,t in zip(parameters,kinds):
            pid=ident();scope[param['id']]=(pid,t);params.append({'id':pid,'type':descriptor(t)})
            if t=='f32': rounded=ident();prelude.append({'op':'f64RoundF32','id':rounded,'value':pid});scope[param['id']]=(rounded,t)
            if param['id'] in addressed:
                cell=ident();prelude.append({'op':'alloc','id':cell,'class':cell_classes[t],'fields':{'value':scope[param['id']][0]}});scope[param['id']]=(cell,'cell:'+t)
                if param['id'] in frame_fields: prelude.append({'op':'store','object':frame_id,'field':frame_fields[param['id']][0],'value':cell})
            elif param['id'] in frame_fields: prelude.append({'op':'store','object':frame_id,'field':frame_fields[param['id']][0],'value':pid})
        current=[scope]
        def pointer_value(value,kind,region):
            if kind not in pointer_wrappers:
                wrapper=ident();argument=ident();pointer_wrappers[kind]=wrapper
                pointer_definitions.append({'op':'function','id':wrapper,'params':[{'id':argument,'type':descriptor(kind)}],'returns':descriptor(kind),'body':[{'op':'return','value':argument}]})
            out=ident();region.append({'op':'call','id':out,'callee':pointer_wrappers[kind],'args':[value]});return out
        def pointer_is_null(value,kind,region):
            null=ident();result=ident();region.extend([{'op':'const','id':null,'type':descriptor(kind),'value':None},{'op':'addressEq' if array_pointer_mode and kind.startswith('scalarptr:') else 'eq','id':result,'left':value,'right':null}]);return result
        def guard_pointer(value,kind,region):
            is_null=pointer_is_null(value,kind,region);region.append({'op':'if','condition':is_null,'then':[{'op':'throw','type':'c.UndefinedBehavior'}],'else':[]})
        def check_return_pointer(value,kind,region):
            if not kind.startswith('ptr:') or kind[4:] not in public_pointer_structs: return
            is_null=pointer_is_null(value,kind,region);alive=[];probe_public(kind[4:],value,alive)
            region.append({'op':'if','condition':is_null,'then':[],'else':alive})
        def frame_addressable(node):
            kind=node.get('kind');parts=node.get('inner',[])
            if kind in ('MemberExpr','ParenExpr','ImplicitCastExpr') and len(parts)==1: return frame_addressable(parts[0])
            if kind=='UnaryOperator' and node.get('opcode')=='*' and len(parts)==1: return frame_addressable(parts[0])
            if kind=='DeclRefExpr':
                ref=node.get('referencedDecl',{}).get('id')
                if ref not in current[0]: return False
                t=current[0][ref][1]
                return t.startswith(('ptr:','refalias:','scalarref:')) or t.startswith(('struct:','cell:')) and ref in frame_locals
            return False
        def scalar_reference(node,want,region):
            while node.get('kind')=='ParenExpr' and len(node.get('inner',[]))==1: node=node['inner'][0]
            if node.get('kind')=='ArraySubscriptExpr':
                array,index,element,boxed,ref=array_location(node,region)
                if ref not in frame_locals or not boxed or element!=want: fail('UNSUPPORTED_FEATURE','C++ array element reference lifetime')
                cell=ident();dynamic=ident();nonnull=ident();region.extend([{'op':'arrayLoad','id':cell,'array':array,'index':index},{'op':'dynamicBox','id':dynamic,'value':cell},{'op':'dynamicRefUnbox','id':nonnull,'value':dynamic,'type':descriptor('cell:'+want)}]);return nonnull
            if node.get('kind')=='MemberExpr' and frame_addressable(node):
                obj,member=field_location(node,region)
                if member[1]!=want or not member[3]: fail('UNSUPPORTED_FEATURE','C++ scalar field reference type')
                cell=ident();region.append({'op':'load','id':cell,'object':obj,'field':member[0]});return cell
            ref=node.get('referencedDecl',{}).get('id')
            if node.get('kind')!='DeclRefExpr' or ref not in current[0] or not frame_addressable(node): fail('UNSUPPORTED_FEATURE','C++ scalar reference binding lifetime')
            value,t=current[0][ref]
            if t not in ('cell:'+want,'scalarref:'+want): fail('UNSUPPORTED_FEATURE','C++ scalar reference binding type')
            return value
        def field_location(node,region,depth=0):
            parts=node.get('inner',[])
            if len(parts)!=1: fail('UNSUPPORTED_FEATURE','C struct member')
            obj,t=expr(parts[0],region,depth+1)
            fields=structs[t.split(':',1)[1]][1] if t.startswith('ptr:' if node.get('isArrow') else 'struct:') else []
            if node.get('isArrow') and t.startswith('ptr:'): guard_pointer(obj,t,region)
            matches=[item for item in fields if item[2]==node.get('referencedMemberDecl') and item[0]==node.get('name')]
            if len(matches)!=1: fail('UNSUPPORTED_FEATURE','C struct member')
            if node.get('isArrow') and t.startswith('ptr:') and t[4:] in public_pointer_structs:
                probe_public(t[4:],obj,region)
            return obj,matches[0]
        def array_location(node,region,depth=0,*,one_past=False):
            parts=node.get('inner',[])
            if len(parts)!=2: fail('UNSUPPORTED_FEATURE','C array subscript')
            base=parts[0];inner=base.get('inner',[])
            if base.get('kind')!='ImplicitCastExpr' or base.get('castKind')!='ArrayToPointerDecay' or len(inner)!=1: fail('UNSUPPORTED_FEATURE','C array base')
            while inner[0].get('kind')=='ImplicitCastExpr' and inner[0].get('castKind')=='NoOp' and len(inner[0].get('inner',[]))==1 and inner[0].get('type',{}).get('qualType')==inner[0]['inner'][0].get('type',{}).get('qualType'):
                inner=inner[0]['inner']
            if inner[0].get('kind')=='DeclRefExpr':
                ref=inner[0].get('referencedDecl',{}).get('id')
                if ref not in current[0]: fail('UNSUPPORTED_FEATURE','C array binding')
                array,kind=current[0][ref]
            elif inner[0].get('kind')=='MemberExpr': ref=None;array,kind=expr(inner[0],region,depth+1)
            else: fail('UNSUPPORTED_FEATURE','C array base')
            if not kind.startswith(('array:','cellarray:')): fail('UNSUPPORTED_FEATURE','C array binding')
            _,element,length=kind.split(':');index,t=expr(parts[1],region,depth+1)
            if t not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','C array index type')
            zero=ident();limit=ident();negative=ident();outside=ident()
            region.extend([{'op':'const','id':zero,'type':{'kind':t},'value':'0'},{'op':'const','id':limit,'type':{'kind':t},'value':length},{'op':'lt','id':negative,'left':index,'right':zero},{'op':'if','condition':negative,'then':[{'op':'throw','type':'c.UndefinedBehavior'}],'else':[]}])
            if one_past:
                region.append({'op':'lt','id':outside,'left':limit,'right':index})
            else:
                inside=ident();region.extend([{'op':'lt','id':inside,'left':index,'right':limit},{'op':'not','id':outside,'value':inside}])
            region.append({'op':'if','condition':outside,'then':[{'op':'throw','type':'c.UndefinedBehavior'}],'else':[]})
            if t=='i64': narrowed=ident();region.append({'op':'i64ToI32','id':narrowed,'value':index});index=narrowed
            return array,index,element,kind.startswith('cellarray:'),ref
        def array_address_pair(left,right,region,depth):
            # Keep the address's original array identity; ordinary object refs
            # cannot represent the valid one-past pointer.
            def unpack(node):
                while node.get('kind') in ('ParenExpr','ImplicitCastExpr') and node.get('castKind')!='ArrayToPointerDecay' and len(node.get('inner',[]))==1:
                    node=node['inner'][0]
                parts=node.get('inner',[])
                if node.get('kind')=='UnaryOperator' and node.get('opcode')=='&' and len(parts)==1 and parts[0].get('kind')=='ArraySubscriptExpr':
                    sub=parts[0];items=sub.get('inner',[])
                elif node.get('kind')=='BinaryOperator' and node.get('opcode')=='+' and len(parts)==2:
                    positions=[i for i in (0,1) if parts[i].get('castKind')=='ArrayToPointerDecay']
                    if len(positions)!=1: return None
                    position=positions[0];items=[parts[position],parts[1-position]];sub={'kind':'ArraySubscriptExpr','inner':items}
                elif node.get('castKind')=='ArrayToPointerDecay':
                    items=[node,{'kind':'IntegerLiteral','type':{'qualType':'int'},'value':'0'}];sub={'kind':'ArraySubscriptExpr','inner':items}
                else: return None
                if len(items)!=2: return None
                base=items[0];base_items=base.get('inner',[])
                if base.get('castKind')!='ArrayToPointerDecay' or len(base_items)!=1 or base_items[0].get('kind')!='DeclRefExpr': return None
                ref=base_items[0].get('referencedDecl',{}).get('id')
                # C does not sequence the operands; do not choose an order for
                # side-effecting index expressions.
                pending=[items[1]]
                while pending:
                    item=pending.pop();pending.extend(item.get('inner',[]))
                    kind=item.get('kind')
                    if kind=='BinaryOperator' and item.get('opcode') in ('+','-','*','/','%'): continue
                    if kind=='UnaryOperator' and item.get('opcode') in ('+','-'): continue
                    if kind not in ('IntegerLiteral','DeclRefExpr','ParenExpr','ImplicitCastExpr'): return None
                return ref,sub
            a=unpack(left);b=unpack(right)
            if a is None or b is None: return None
            if a[0]!=b[0] or a[0] not in frame_locals: fail('UNSUPPORTED_FEATURE','C pointer comparison provenance')
            _,i,element,_,_=array_location(a[1],region,depth,one_past=True)
            _,j,other,_,_=array_location(b[1],region,depth,one_past=True)
            if element!=other: fail('UNSUPPORTED_FEATURE','C pointer comparison element')
            return i,j
        def array_pointer(node,region,depth=0):
            array,index,element,boxed,ref=array_location(node,region,depth,one_past=True)
            if ref not in frame_fields or boxed or element not in cell_classes: fail('UNSUPPORTED_FEATURE','C array pointer lifetime')
            wide=ident();out=ident();region.extend([{'op':'i32ToI64','id':wide,'value':index},{'op':'addressFromArray','id':out,'array':array,'index':wide}])
            kind='scalarptr:'+element;return pointer_value(out,kind,region),kind
        def pointer_step(pointer,kind,index,index_type,region):
            if not kind.startswith('scalarptr:') or index_type not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','C pointer arithmetic type')
            if index_type=='i32': wide=ident();region.append({'op':'i32ToI64','id':wide,'value':index});index=wide
            result=ident();region.append({'op':'addressAdd','id':result,'address':pointer,'delta':index});return pointer_value(result,kind,region),kind
        def direct_array_dereference(node):
            parts=node.get('inner',[])
            if node.get('kind')!='UnaryOperator' or node.get('opcode')!='*' or len(parts)!=1: return None
            source=parts[0]
            while source.get('kind')=='ParenExpr' and len(source.get('inner',[]))==1: source=source['inner'][0]
            operands=source.get('inner',[])
            if source.get('kind')!='BinaryOperator' or source.get('opcode')!='+' or len(operands)!=2: return None
            for position in (0,1):
                if operands[position].get('kind')=='ImplicitCastExpr' and operands[position].get('castKind')=='ArrayToPointerDecay': return {'kind':'ArraySubscriptExpr','type':node.get('type',{}),'inner':[operands[position],operands[1-position]]}
            return None
        def bool_to_int(value,region):
            entry=ident();yes=ident();no=ident();one=ident();zero=ident();out=ident()
            blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':value,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}],'term':{'kind':'yield','value':one}},{'id':no,'params':[],'body':[{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'}],'term':{'kind':'yield','value':zero}}]
            blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks});return out,'i32'
        def predicate_result(value,region,condition):
            return (value,'bool') if condition or language=='cpp' else bool_to_int(value,region)
        def copy_array(value,kind,region,target=None):
            _,element,length=kind.split(':');size=ident();zero=ident();one=ident();region.extend([{'op':'const','id':size,'type':{'kind':'i32'},'value':length},{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'}])
            if target is None: target=ident();region.append({'op':'arrayNew','id':target,'element':descriptor(element),'length':size})
            cursor=ident();final=ident();test=ident();loaded=ident();next_index=ident()
            region.append({'op':'loop','state':[{'id':cursor,'initial':zero,'result':final}],'condition':[{'op':'lt','id':test,'left':cursor,'right':size}],'test':test,'body':[{'op':'arrayLoad','id':loaded,'array':value,'index':cursor},{'op':'arrayStore','array':target,'index':cursor,'value':loaded},{'op':'add','id':next_index,'left':cursor,'right':one}],'next':[next_index]});return target
        def copy_struct(value,kind,region):
            if kind.startswith('array:'): return copy_array(value,kind,region)
            if not kind.startswith('struct:'): return value
            nominal,fields=structs[kind[7:]];values={}
            for name,field_type,_,boxed in fields:
                loaded=ident();region.append({'op':'load','id':loaded,'object':value,'field':name})
                if boxed:
                    scalar=ident();cell=ident();region.extend([{'op':'load','id':scalar,'object':loaded,'field':'value'},{'op':'alloc','id':cell,'class':cell_classes[field_type],'fields':{'value':scalar}}]);loaded=cell
                else: loaded=copy_struct(loaded,field_type,region)
                values[name]=loaded
            out=ident();region.append({'op':'alloc','id':out,'class':nominal,'fields':values});return out
        def assign_struct(target,value,kind,region):
            fields=structs[kind[7:]][1];values=[]
            for name,field_type,_,boxed in fields:
                loaded=ident();region.append({'op':'load','id':loaded,'object':value,'field':name})
                if boxed:
                    scalar=ident();region.append({'op':'load','id':scalar,'object':loaded,'field':'value'});loaded=scalar
                values.append((name,field_type,loaded,boxed))
            for name,field_type,loaded,boxed in values:
                if boxed:
                    cell=ident();region.extend([{'op':'load','id':cell,'object':target,'field':name},{'op':'store','object':cell,'field':'value','value':loaded}])
                elif field_type.startswith('array:'):
                    array=ident();region.append({'op':'load','id':array,'object':target,'field':name});copy_array(loaded,field_type,region,target=array)
                elif field_type.startswith('struct:'):
                    nested=ident();region.append({'op':'load','id':nested,'object':target,'field':name});assign_struct(nested,loaded,field_type,region)
                else: region.append({'op':'store','object':target,'field':name,'value':loaded})
        def zero_value(kind,region):
            if kind in ('f32','f64'):
                out=ident();region.append({'op':'f64','id':out,'bits':'0000000000000000'});return out
            if kind in ('bool','i32','i64'):
                out=ident();region.append({'op':'const','id':out,'type':descriptor(kind),'value':False if kind=='bool' else '0'});return out
            if kind.startswith('array:'):
                _,element,length=kind.split(':');size=ident();out=ident();region.extend([{'op':'const','id':size,'type':{'kind':'i32'},'value':length},{'op':'arrayNew','id':out,'element':descriptor(element),'length':size}]);return out
            if kind.startswith('struct:'):
                nominal,fields=structs[kind[7:]];values={}
                for name,field_type,_,boxed in fields:
                    value=zero_value(field_type,region)
                    if boxed:
                        cell=ident();region.append({'op':'alloc','id':cell,'class':cell_classes[field_type],'fields':{'value':value}});value=cell
                    values[name]=value
                out=ident();region.append({'op':'alloc','id':out,'class':nominal,'fields':values});return out
            fail('UNSUPPORTED_FEATURE','C implicit zero initializer')
        def array_init(n,kind,region,depth=0,*,boxed=False):
            _,element,length=kind.split(':');children=n.get('inner',[]);source_range=n.get('range',{});start=source_range.get('begin',{}).get('offset');end=source_range.get('end',{}).get('offset');filler=n.get('array_filler',[])
            if filler:
                if children or filler[0].get('kind')!='ImplicitValueInitExpr': fail('UNSUPPORTED_FEATURE','C array filler')
                children=filler[1:]
            if len(children)>int(length) or not isinstance(start,int) or not isinstance(end,int) or re.search(rb'\.[A-Za-z_]|\[',raw[start:end+1]): fail('UNSUPPORTED_FEATURE','C array initializer form')
            size=ident();out=ident();storage={'kind':'ref','nominal':cell_classes[element],'nullable':True} if boxed else descriptor(element)
            region.extend([{'op':'const','id':size,'type':{'kind':'i32'},'value':length},{'op':'arrayNew','id':out,'element':storage,'length':size}])
            if boxed:
                zero_index=ident();one=ident();zero=ident();cursor=ident();final=ident();test=ident();cell=ident();next_index=ident()
                region.extend([{'op':'const','id':zero_index,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'f64','id':zero,'bits':'0000000000000000'} if element in ('f32','f64') else {'op':'const','id':zero,'type':descriptor(element),'value':False if element=='bool' else '0'},{'op':'loop','state':[{'id':cursor,'initial':zero_index,'result':final}],'condition':[{'op':'lt','id':test,'left':cursor,'right':size}],'test':test,'body':[{'op':'alloc','id':cell,'class':cell_classes[element],'fields':{'value':zero}},{'op':'arrayStore','array':out,'index':cursor,'value':cell},{'op':'add','id':next_index,'left':cursor,'right':one}],'next':[next_index]}])
            for i,child in enumerate(children):
                value,t=expr(child,region,depth+1)
                if t!=element: fail('UNSUPPORTED_FEATURE','C array initializer conversion')
                index=ident();region.append({'op':'const','id':index,'type':{'kind':'i32'},'value':str(i)})
                if boxed:
                    cell=ident();region.extend([{'op':'arrayLoad','id':cell,'array':out,'index':index},{'op':'store','object':cell,'field':'value','value':value}])
                else: region.append({'op':'arrayStore','array':out,'index':index,'value':value})
            return out,('cellarray:'+element+':'+length if boxed else kind)
        def checked_signed(left,right,kind,operator,region):
            zero=ident();value=ident();left_neg=ident();right_neg=ident();value_neg=ident();same_inputs=ident();same_result=ident();different_result=ident()
            region.extend([{'op':'const','id':zero,'type':{'kind':kind},'value':'0'},{'op':'add' if operator=='+' else 'sub','id':value,'left':left,'right':right},{'op':'lt','id':left_neg,'left':left,'right':zero},{'op':'lt','id':right_neg,'left':right,'right':zero},{'op':'lt','id':value_neg,'left':value,'right':zero},{'op':'eq','id':same_inputs,'left':left_neg,'right':right_neg},{'op':'eq','id':same_result,'left':left_neg,'right':value_neg},{'op':'not','id':different_result,'value':same_result}])
            candidate=same_inputs
            if operator=='-': candidate=ident();region.append({'op':'not','id':candidate,'value':same_inputs})
            region.append({'op':'if','condition':candidate,'then':[{'op':'if','condition':different_result,'then':[{'op':'throw','type':'c.UndefinedBehavior'}],'else':[]}],'else':[]})
            return value,kind
        def checked_product_or_division(left,right,kind,operator,region):
            zero=ident();minus=ident();minimum=ident();region.extend([{'op':'const','id':zero,'type':{'kind':kind},'value':'0'},{'op':'const','id':minus,'type':{'kind':kind},'value':'-1'},{'op':'const','id':minimum,'type':{'kind':kind},'value':str(-(1<<(32 if kind=='i32' else 64)-1))}])
            def bad_if(test,body): return {'op':'if','condition':test,'then':body,'else':[]}
            throw=[{'op':'throw','type':'c.UndefinedBehavior'}]
            if operator in ('/','%'):
                zero_divisor=ident();min_left=ident();minus_right=ident();region.extend([{'op':'eq','id':zero_divisor,'left':right,'right':zero},bad_if(zero_divisor,throw),{'op':'eq','id':min_left,'left':left,'right':minimum},{'op':'eq','id':minus_right,'left':right,'right':minus},bad_if(min_left,[bad_if(minus_right,throw)])])
                quotient=ident();region.append({'op':'div','id':quotient,'left':left,'right':right})
                if operator=='/': return quotient,kind
                product=ident();value=ident();region.extend([{'op':'mul','id':product,'left':quotient,'right':right},{'op':'sub','id':value,'left':left,'right':product}]);return value,kind
            value=ident();left_zero=ident();nonzero=ident();min_product=ident();minus_left=ident();quotient=ident();same=ident();different=ident()
            region.extend([{'op':'mul','id':value,'left':left,'right':right},{'op':'eq','id':left_zero,'left':left,'right':zero},{'op':'not','id':nonzero,'value':left_zero}])
            body=[{'op':'eq','id':min_product,'left':value,'right':minimum},{'op':'eq','id':minus_left,'left':left,'right':minus},bad_if(min_product,[bad_if(minus_left,throw)]),{'op':'div','id':quotient,'left':value,'right':left},{'op':'eq','id':same,'left':quotient,'right':right},{'op':'not','id':different,'value':same},bad_if(different,throw)]
            region.append(bad_if(nonzero,body));return value,kind
        def expr(n,region,depth=0,condition=False):
            if depth>64: fail('RESOURCE_LIMIT','C expression depth')
            kind=n.get('kind');children=n.get('inner',[]);typename=n.get('type',{}).get('qualType')
            if condition and typename in mapping and is_pointer(mapping[typename]):
                value,t=expr(n,region,depth+1);empty=pointer_is_null(value,t,region);out=ident();region.append({'op':'not','id':out,'value':empty});return out,'bool'
            if kind=='ImplicitCastExpr' and n.get('castKind')=='NullToPointer' and typename in mapping and is_pointer(mapping[typename]) and len(children)==1:
                out=ident();region.append({'op':'const','id':out,'type':descriptor(mapping[typename]),'value':None});return out,mapping[typename]
            if kind=='ImplicitCastExpr' and condition and len(children)==1 and n.get('castKind')=='IntegralCast' and typename=='int' and children[0].get('type',{}).get('qualType') in ('_Bool','bool'):
                return expr(children[0],region,depth+1,condition=True)
            if kind=='ImplicitCastExpr' and condition and len(children)==1 and n.get('castKind')=='PointerToBoolean' and typename=='bool':
                return expr(children[0],region,depth+1,condition=True)
            if kind in ('ImplicitCastExpr','CStyleCastExpr','CXXStaticCastExpr') and len(children)==1 and n.get('castKind')=='IntegralToBoolean' and typename in ('_Bool','bool') and children[0].get('type',{}).get('qualType') in ('int','long'):
                return expr(children[0],region,depth+1,condition=True)
            if kind in ('ImplicitCastExpr','CStyleCastExpr','CXXStaticCastExpr') and len(children)==1 and n.get('castKind')=='FloatingToBoolean' and typename in ('_Bool','bool') and children[0].get('type',{}).get('qualType') in ('float','double'):
                return expr(children[0],region,depth+1,condition=True)
            if condition and typename in ('float','double'):
                operand,t=expr(n,region,depth+1)
                if t not in ('f32','f64'): fail('UNSUPPORTED_FEATURE','C floating condition')
                zero=ident();equal=ident();value=ident();region.extend([{'op':'f64','id':zero,'bits':'0000000000000000'},{'op':'f64Eq','id':equal,'left':operand,'right':zero},{'op':'not','id':value,'value':equal}]);return value,'bool'
            if condition and typename in ('int','long') and not (kind=='BinaryOperator' and n.get('opcode') in ('<','>','<=','>=','==','!=','&&','||') or kind=='UnaryOperator' and n.get('opcode')=='!'):
                operand,t=expr(n,region,depth+1)
                if t not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','C scalar condition')
                zero=ident();equal=ident();value=ident();region.extend([{'op':'const','id':zero,'type':{'kind':t},'value':'0'},{'op':'eq','id':equal,'left':operand,'right':zero},{'op':'not','id':value,'value':equal}]);return value,'bool'
            if kind in ('ImplicitCastExpr','CStyleCastExpr','CXXStaticCastExpr') and len(children)==1:
                child_type=children[0].get('type',{}).get('qualType')
                if n.get('castKind')=='FloatingToIntegral' and typename in ('int','long') and child_type in ('float','double'):
                    operand,t=expr(children[0],region,depth+1)
                    if t not in ('f32','f64'): fail('UNSUPPORTED_FEATURE','C binary64 to integer conversion')
                    lower=f64_to_i32_checked if typename=='int' else f64_to_i64_checked
                    return lower(region,ident,operand,invalid_body=[{'op':'throw','type':'c.UndefinedBehavior'}]),mapping[typename]
                if n.get('castKind')=='FloatingCast' and typename in ('float','double') and child_type in ('float','double'):
                    operand,t=expr(children[0],region,depth+1);target=mapping[typename]
                    if t==target: return operand,target
                    if t=='f32' and target=='f64': return operand,target
                    if t=='f64' and target=='f32': result=ident();region.append({'op':'f64RoundF32','id':result,'value':operand});return result,target
                    fail('UNSUPPORTED_FEATURE','C floating conversion')
                if n.get('castKind')=='IntegralToFloating' and typename=='float' and child_type in ('int','long'):
                    operand,t=expr(children[0],region,depth+1)
                    if t=='i64': value=bigint_to_f64(region,ident,signed_i64_to_bigint(region,ident,operand),precision=24)
                    elif t=='i32': value=ident();region.append({'op':'i32ToF64','id':value,'value':operand})
                    else: fail('UNSUPPORTED_FEATURE','C integer to binary32 conversion')
                    rounded=ident();region.append({'op':'f64RoundF32','id':rounded,'value':value});return rounded,'f32'
                if n.get('castKind')=='IntegralToFloating' and typename=='double' and child_type in ('int','long'):
                    operand,t=expr(children[0],region,depth+1)
                    if t=='i64': return i64_to_f64(region,ident,operand),'f64'
                    if t!='i32': fail('UNSUPPORTED_FEATURE','C integer to binary64 conversion')
                    value=ident();region.append({'op':'i32ToF64','id':value,'value':operand});return value,'f64'
                if n.get('castKind')=='IntegralCast' and typename in ('int','long') and child_type in ('_Bool','bool'):
                    operand,t=expr(children[0],region,depth+1)
                    if t!='bool': fail('UNSUPPORTED_FEATURE','C boolean conversion')
                    value,_=bool_to_int(operand,region)
                    if typename=='long': widened=ident();region.append({'op':'i32ToI64','id':widened,'value':value});return widened,'i64'
                    return value,'i32'
                if n.get('castKind')=='IntegralCast' and typename=='long' and child_type=='int':
                    operand,t=expr(children[0],region,depth+1)
                    if t!='i32': fail('UNSUPPORTED_FEATURE','C integer widening')
                    value=ident();region.append({'op':'i32ToI64','id':value,'value':operand});return value,'i64'
                if kind in ('CStyleCastExpr','CXXStaticCastExpr') and n.get('castKind')=='NoOp' and typename==child_type and typename in mapping:
                    return expr(children[0],region,depth+1,condition)
            if array_pointer_mode and kind=='ImplicitCastExpr' and n.get('castKind')=='ArrayToPointerDecay' and len(children)==1:
                zero={'kind':'IntegerLiteral','type':{'qualType':'int'},'value':'0'}
                return array_pointer({'kind':'ArraySubscriptExpr','inner':[n,zero]},region,depth)
            if kind in ('ParenExpr','ImplicitCastExpr') and len(children)==1:
                if kind=='ImplicitCastExpr' and (n.get('castKind') not in ('LValueToRValue','NoOp') or typename!=children[0].get('type',{}).get('qualType')): fail('UNSUPPORTED_FEATURE','C implicit conversion')
                return expr(children[0],region,depth+1,condition)
            if kind=='DeclRefExpr':
                ref=n.get('referencedDecl',{}).get('id')
                if ref not in current[0]: fail('UNRESOLVED_BINDING','C local binding')
                value,t=current[0][ref]
                if t.startswith(('cell:','scalarref:')):
                    loaded=ident();region.append({'op':'load','id':loaded,'object':value,'field':'value'});return loaded,t.split(':',1)[1]
                if t.startswith('refalias:'): return value,'struct:'+t[9:]
                return value,t
            if kind=='ImplicitValueInitExpr' and typename in mapping:
                t=mapping[typename];return zero_value(t,region),t
            if array_pointer_mode and kind=='ArraySubscriptExpr' and len(children)==2 and children[0].get('castKind')!='ArrayToPointerDecay':
                pointer,pt=expr(children[0],region,depth+1);index,it=expr(children[1],region,depth+1);pointer,pt=pointer_step(pointer,pt,index,it,region)
                out=ident();region.append({'op':'addressLoad','id':out,'address':pointer});return out,pt[10:]
            if kind=='ArraySubscriptExpr':
                array,index,element,boxed,_=array_location(n,region,depth);out=ident();region.append({'op':'arrayLoad','id':out,'array':array,'index':index})
                if boxed: value=ident();region.append({'op':'load','id':value,'object':out,'field':'value'});out=value
                return out,element
            if array_pointer_mode and kind=='UnaryOperator' and n.get('opcode')=='&' and len(children)==1 and children[0].get('kind')=='ArraySubscriptExpr':
                sub=children[0].get('inner',[])
                if len(sub)==2 and sub[0].get('castKind')!='ArrayToPointerDecay':
                    pointer,pt=expr(sub[0],region,depth+1);index,it=expr(sub[1],region,depth+1);value,t=pointer_step(pointer,pt,index,it,region)
                    if mapping.get(typename)!=t: fail('UNSUPPORTED_FEATURE','C pointer subscript address type')
                    return value,t
                return array_pointer(children[0],region,depth)
            if array_pointer_mode and language=='c' and kind=='UnaryOperator' and n.get('opcode')=='&' and len(children)==1 and children[0].get('kind')=='UnaryOperator' and children[0].get('opcode')=='*':
                operands=children[0].get('inner',[])
                if len(operands)!=1: fail('UNSUPPORTED_FEATURE','C address dereference')
                value,t=expr(operands[0],region,depth+1)
                if not t.startswith('scalarptr:') or mapping.get(typename)!=t: fail('UNSUPPORTED_FEATURE','C address dereference type')
                return value,t

            if kind=='UnaryOperator' and n.get('opcode')=='&' and len(children)==1 and children[0].get('kind')=='ArraySubscriptExpr':
                sub=children[0].get('inner',[]);base=sub[0] if sub else {};base_parts=base.get('inner',[]);index_node=sub[1] if len(sub)==2 else {}
                while index_node.get('kind')=='ParenExpr' and len(index_node.get('inner',[]))==1: index_node=index_node['inner'][0]
                ref=base_parts[0].get('referencedDecl',{}).get('id') if len(base_parts)==1 else None
                if ref not in current[0] or not current[0][ref][1].startswith('cellarray:') or index_node.get('kind')!='IntegerLiteral' or index_node.get('type',{}).get('qualType') not in ('int','long') or not 0<=int(index_node.get('value','-1'))<int(current[0][ref][1].split(':')[2]): fail('UNSUPPORTED_FEATURE','C array element pointer requires in-bounds constant index')
                array,index,element,boxed,ref=array_location(children[0],region,depth)
                if ref not in frame_locals or not boxed or mapping.get(typename)!='scalarptr:'+element: fail('UNSUPPORTED_FEATURE','C array element pointer lifetime')
                cell=ident();region.append({'op':'arrayLoad','id':cell,'array':array,'index':index});ptr='scalarptr:'+element;return pointer_value(cell,ptr,region),ptr
            if array_pointer_mode and kind=='UnaryOperator' and n.get('opcode')=='&' and len(children)==1 and children[0].get('kind')=='DeclRefExpr':
                ref=children[0].get('referencedDecl',{}).get('id')
                if ref not in frame_fields or ref not in current[0] or not current[0][ref][1].startswith('cell:'): fail('UNSUPPORTED_FEATURE','C scalar pointer lifetime')
                obj,t=current[0][ref];element=t.split(':',1)[1];out=ident();region.append({'op':'addressFromField','id':out,'object':obj,'field':'value'});ptr='scalarptr:'+element
                if mapping.get(typename)!=ptr: fail('UNSUPPORTED_FEATURE','C scalar pointer type')
                return pointer_value(out,ptr,region),ptr
            if array_pointer_mode and kind=='UnaryOperator' and n.get('opcode')=='&' and len(children)==1 and children[0].get('kind')=='MemberExpr':
                if not frame_addressable(children[0]): fail('UNSUPPORTED_FEATURE','C struct field pointer lifetime')
                obj,member=field_location(children[0],region,depth);field_name,element,_,boxed=member
                if not boxed or element not in cell_classes: fail('UNSUPPORTED_FEATURE','C struct field address type')
                cell=ident();out=ident();region.extend([{'op':'load','id':cell,'object':obj,'field':field_name},{'op':'addressFromField','id':out,'object':cell,'field':'value'}]);ptr='scalarptr:'+element
                if mapping.get(typename)!=ptr: fail('UNSUPPORTED_FEATURE','C struct field pointer type')
                return pointer_value(out,ptr,region),ptr
            if kind=='UnaryOperator' and n.get('opcode')=='&' and len(children)==1 and children[0].get('kind')=='DeclRefExpr':
                ref=children[0].get('referencedDecl',{}).get('id')
                if ref not in current[0] or not (current[0][ref][1].startswith(('refalias:','scalarref:')) or ref in frame_locals and current[0][ref][1].startswith(('struct:','cell:'))): fail('UNSUPPORTED_FEATURE','C pointer lifetime')
                value,t=current[0][ref];ptr='ptr:'+t[9:] if t.startswith('refalias:') else 'ptr:'+t[7:] if t.startswith('struct:') else 'scalarptr:'+t.split(':',1)[1];return pointer_value(value,ptr,region),ptr
            if kind=='UnaryOperator' and n.get('opcode')=='&' and len(children)==1 and children[0].get('kind')=='MemberExpr':
                if not frame_addressable(children[0]): fail('UNSUPPORTED_FEATURE','C subobject pointer lifetime')
                obj,member=field_location(children[0],region,depth);field_name,t,_,boxed=member
                if boxed:
                    value=ident();region.append({'op':'load','id':value,'object':obj,'field':field_name});ptr='scalarptr:'+t
                elif t.startswith('struct:'):
                    value=ident();region.append({'op':'load','id':value,'object':obj,'field':field_name});ptr='ptr:'+t[7:]
                else: fail('UNSUPPORTED_FEATURE','C subobject pointer')
                if mapping.get(typename)!=ptr: fail('UNSUPPORTED_FEATURE','C subobject pointer type')
                return pointer_value(value,ptr,region),ptr
            if kind=='UnaryOperator' and n.get('opcode')=='*' and len(children)==1:
                direct=direct_array_dereference(n)
                if direct is not None:
                    array,index,element,boxed,_=array_location(direct,region,depth);value=ident();region.append({'op':'arrayLoad','id':value,'array':array,'index':index})
                    if boxed: loaded=ident();region.append({'op':'load','id':loaded,'object':value,'field':'value'});value=loaded
                    return value,element
                value,t=expr(children[0],region,depth+1)
                if not is_pointer(t): fail('UNSUPPORTED_FEATURE','C pointer dereference')
                guard_pointer(value,t,region)
                if t.startswith('ptr:') and t[4:] in public_pointer_structs:
                    probe_public(t[4:],value,region)
                if t.startswith('scalarptr:'):
                    loaded=ident()
                    if array_pointer_mode: region.append({'op':'addressLoad','id':loaded,'address':value})
                    else: region.append({'op':'load','id':loaded,'object':value,'field':'value'})
                    return loaded,t[10:]
                return value,'struct:'+t[4:]
            if language=='cpp' and kind=='CXXConstructExpr' and typename in mapping and mapping[typename].startswith('struct:') and len(children)==1:
                ctor=n.get('ctorType',{}).get('qualType','');child=children[0]
                nominal=mapping[typename][7:];constructor=r'void \((?:const '+re.escape(nominal)+r' &|'+re.escape(nominal)+r' &&)\)(?: noexcept)?'
                if not re.fullmatch(constructor,ctor) or child.get('kind')!='ImplicitCastExpr' or child.get('castKind')!='NoOp' or len(child.get('inner',[]))!=1 or child['inner'][0].get('type',{}).get('qualType')!=typename: fail('UNSUPPORTED_FEATURE','C++ struct constructor')
                return expr(child['inner'][0],region,depth+1)
            if kind=='InitListExpr' and typename in mapping and mapping[typename].startswith('struct:'):
                struct_kind=mapping[typename];nominal,fields=structs[struct_kind[7:]]
                if len(children)!=len(fields): fail('UNSUPPORTED_FEATURE','C partial struct initialization')
                source_range=n.get('range',{});start=source_range.get('begin',{}).get('offset');end=source_range.get('end',{}).get('offset')
                if not isinstance(start,int) or not isinstance(end,int) or re.search(rb'\.[A-Za-z_]|\[',raw[start:end+1]): fail('UNSUPPORTED_FEATURE','C designated struct initializer')
                values={}
                for child,(field_name,field_type,_,boxed) in zip(children,fields):
                    value,t=expr(child,region,depth+1)
                    if t!=field_type: fail('UNSUPPORTED_FEATURE','C struct initializer conversion')
                    if boxed:
                        cell=ident();region.append({'op':'alloc','id':cell,'class':cell_classes[t],'fields':{'value':value}});value=cell
                    else: value=copy_struct(value,t,region)
                    values[field_name]=value
                out=ident();region.append({'op':'alloc','id':out,'class':nominal,'fields':values});return out,struct_kind
            if kind=='InitListExpr' and typename in mapping and mapping[typename].startswith('array:'):
                return array_init(n,mapping[typename],region,depth)
            if kind=='MemberExpr' and len(children)==1:
                obj,member=field_location(n,region,depth);out=ident();region.append({'op':'load','id':out,'object':obj,'field':member[0]})
                if member[3]: value=ident();region.append({'op':'load','id':value,'object':out,'field':'value'});out=value
                return out,member[1]
            if kind=='UnaryOperator' and n.get('opcode')=='~' and len(children)==1:
                operand,t=expr(children[0],region,depth+1)
                if t not in ('i32','i64') or mapping.get(typename)!=t: fail('UNSUPPORTED_FEATURE','C bitwise operand conversion')
                return bit_not(region,ident,operand,t),t
            if kind=='BinaryOperator' and n.get('opcode') in ('&','|','^') and len(children)==2:
                left,lt=expr(children[0],region,depth+1);right,rt=expr(children[1],region,depth+1)
                if lt!=rt or lt not in ('i32','i64') or mapping.get(typename)!=lt: fail('UNSUPPORTED_FEATURE','C bitwise operand conversion')
                return bit_binary(region,ident,left,right,lt,{'&':'and','|':'or','^':'xor'}[n['opcode']]),lt
            if kind=='BinaryOperator' and n.get('opcode') in ('<<','>>') and len(children)==2:
                left,lt=expr(children[0],region,depth+1);right,rt=expr(children[1],region,depth+1)
                if lt not in ('i32','i64') or rt not in ('i32','i64') or mapping.get(typename)!=lt: fail('UNSUPPORTED_FEATURE','C shift conversion')
                zero=ident();width=ident();negative=ident();inside=ident();outside=ident()
                region.extend([{'op':'const','id':zero,'type':{'kind':rt},'value':'0'},{'op':'const','id':width,'type':{'kind':rt},'value':'32' if lt=='i32' else '64'},{'op':'lt','id':negative,'left':right,'right':zero},{'op':'if','condition':negative,'then':[{'op':'throw','type':'c.UndefinedBehavior'}],'else':[]},{'op':'lt','id':inside,'left':right,'right':width},{'op':'not','id':outside,'value':inside},{'op':'if','condition':outside,'then':[{'op':'throw','type':'c.UndefinedBehavior'}],'else':[]}])
                if rt=='i64': narrowed=ident();region.append({'op':'i64ToI32','id':narrowed,'value':right});right=narrowed
                if n['opcode']=='>>': return bit_shift(region,ident,left,right,lt,'right'),lt
                if language=='c':
                    zero_value=ident();left_negative=ident();region.extend([{'op':'const','id':zero_value,'type':{'kind':lt},'value':'0'},{'op':'lt','id':left_negative,'left':left,'right':zero_value},{'op':'if','condition':left_negative,'then':[{'op':'throw','type':'c.UndefinedBehavior'}],'else':[]}])
                result=bit_shift(region,ident,left,right,lt,'left')
                if language=='c':
                    result_negative=ident();reversed_value=bit_shift(region,ident,result,right,lt,'unsignedRight');same=ident();different=ident()
                    region.extend([{'op':'lt','id':result_negative,'left':result,'right':zero_value},{'op':'if','condition':result_negative,'then':[{'op':'throw','type':'c.UndefinedBehavior'}],'else':[]},{'op':'eq','id':same,'left':reversed_value,'right':left},{'op':'not','id':different,'value':same},{'op':'if','condition':different,'then':[{'op':'throw','type':'c.UndefinedBehavior'}],'else':[]}])
                return result,lt
            if kind=='UnaryOperator' and n.get('opcode')=='!' and len(children)==1:
                operand,t=expr(children[0],region,depth+1,condition=True)
                if t!='bool': fail('UNSUPPORTED_FEATURE','C logical negation operand')
                value=ident();region.append({'op':'not','id':value,'value':operand});return predicate_result(value,region,condition)
            if kind=='BinaryOperator' and len(children)==2 and n.get('opcode') in ('&&','||'):
                left,lt=expr(children[0],region,depth+1,condition=True)
                if lt!='bool': fail('UNSUPPORTED_FEATURE','C logical truthiness conversion')
                rhs=[];right,rt=expr(children[1],rhs,depth+1,condition=True)
                if rt!='bool': fail('UNSUPPORTED_FEATURE','C logical truthiness conversion')
                is_and=n['opcode']=='&&';short=ident();constant=[{'op':'const','id':short,'type':{'kind':'bool'},'value':not is_and}]
                entry=ident();yes=ident();no=ident();out=ident()
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':left,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                        {'id':yes,'params':[],'body':rhs if is_and else constant,'term':{'kind':'yield','value':right if is_and else short}},
                        {'id':no,'params':[],'body':constant if is_and else rhs,'term':{'kind':'yield','value':short if is_and else right}}]
                blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks});return predicate_result(out,region,condition)
            if kind=='BinaryOperator' and n.get('opcode') in ('<','>','<=','>=','==','!=') and len(children)==2:
                pair=array_address_pair(children[0],children[1],region,depth)
                if pair is None:
                    left,lt=expr(children[0],region,depth+1);right,rt=expr(children[1],region,depth+1)
                else: left,right=pair;lt=rt='i32'
                operator=n['opcode'];equality=operator in ('==','!=')
                if lt==rt and lt in ('f32','f64'):
                    code={'==':'f64Eq','!=':'f64Eq','<':'f64Lt','<=':'f64Le','>':'f64Gt','>=':'f64Ge'}[operator]
                    value=ident();region.append({'op':code,'id':value,'left':left,'right':right})
                    if operator=='!=' :
                        inverse=ident();region.append({'op':'not','id':inverse,'value':value});value=inverse
                    return predicate_result(value,region,condition)
                if array_pointer_mode and lt==rt and lt.startswith('scalarptr:'):
                    if operator in ('>','<='): left,right=right,left
                    value=ident();region.append({'op':'addressEq' if equality else 'addressLt','id':value,'left':left,'right':right})
                    if operator in ('!=','<=','>='): inverse=ident();region.append({'op':'not','id':inverse,'value':value});value=inverse
                    return predicate_result(value,region,condition)
                if lt!=rt or not equality and lt not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','C comparison conversion')
                if operator in ('>','<='): left,right=right,left
                value=ident();region.append({'op':'eq' if equality else 'lt','id':value,'left':left,'right':right})
                if operator in ('!=','<=','>='):
                    inverse=ident();region.append({'op':'not','id':inverse,'value':value});value=inverse
                return predicate_result(value,region,condition)
            if array_pointer_mode and kind=='BinaryOperator' and n.get('opcode') in ('+','-') and len(children)==2 and mapping.get(typename,'').startswith('scalarptr:'):
                left,lt=expr(children[0],region,depth+1);right,rt=expr(children[1],region,depth+1)
                if n['opcode']=='-':
                    if rt not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','C pointer decrement type')
                    zero=ident();region.append({'op':'const','id':zero,'type':{'kind':rt},'value':'0'});right,_=checked_signed(zero,right,rt,'-',region)
                if lt.startswith('scalarptr:'): return pointer_step(left,lt,right,rt,region)
                if n['opcode']=='-': fail('UNSUPPORTED_FEATURE','C pointer decrement operand')
                return pointer_step(right,rt,left,lt,region)
            if kind=='BinaryOperator' and n.get('opcode') in ('+','-') and len(children)==2:
                pair=array_address_pair(children[0],children[1],region,depth) if n['opcode']=='-' else None
                if pair is not None:
                    if mapping.get(typename)!='i64': fail('UNSUPPORTED_FEATURE','C pointer difference type')
                    left,right=pair;wide_left=ident();wide_right=ident();out=ident()
                    region.extend([{'op':'i32ToI64','id':wide_left,'value':left},{'op':'i32ToI64','id':wide_right,'value':right},{'op':'sub','id':out,'left':wide_left,'right':wide_right}]);return out,'i64'
                left,lt=expr(children[0],region,depth+1);right,rt=expr(children[1],region,depth+1)
                if lt==rt and lt in ('f32','f64') and mapping.get(typename)==lt:
                    value=ident();region.append({'op':'f64Add' if n['opcode']=='+' else 'f64Sub','id':value,'left':left,'right':right})
                    if lt=='f32': rounded=ident();region.append({'op':'f64RoundF32','id':rounded,'value':value});value=rounded
                    return value,lt
                if array_pointer_mode and n['opcode']=='-' and lt==rt and lt.startswith('scalarptr:'):
                    if mapping.get(typename)!='i64': fail('UNSUPPORTED_FEATURE','C pointer difference type')
                    result=ident();region.append({'op':'addressDiff','id':result,'left':left,'right':right});return result,'i64'
                if lt!=rt or lt not in ('i32','i64') or mapping.get(typename)!=lt: fail('UNSUPPORTED_FEATURE','C arithmetic conversion')
                return checked_signed(left,right,lt,n['opcode'],region)
            if kind=='BinaryOperator' and n.get('opcode') in ('*','/','%') and len(children)==2:
                left,lt=expr(children[0],region,depth+1);right,rt=expr(children[1],region,depth+1)
                if lt==rt and lt in ('f32','f64') and mapping.get(typename)==lt and n['opcode'] in ('*','/'):
                    value=ident();region.append({'op':'f64Mul' if n['opcode']=='*' else 'f64DivIEEE','id':value,'left':left,'right':right})
                    if lt=='f32': rounded=ident();region.append({'op':'f64RoundF32','id':rounded,'value':value});value=rounded
                    return value,lt
                if lt!=rt or lt not in ('i32','i64') or mapping.get(typename)!=lt: fail('UNSUPPORTED_FEATURE','C arithmetic conversion')
                return checked_product_or_division(left,right,lt,n['opcode'],region)
            if kind=='ConditionalOperator' and len(children)==3 and typename in mapping:
                test,ct=expr(children[0],region,depth+1,condition=True)
                if ct!='bool': fail('UNSUPPORTED_FEATURE','C conditional truthiness conversion')
                yes_body=[];yes_value,yt=expr(children[1],yes_body,depth+1)
                no_body=[];no_value,nt=expr(children[2],no_body,depth+1)
                if yt!=nt or yt!=mapping[typename]: fail('UNSUPPORTED_FEATURE','C conditional conversion')
                entry=ident();yes=ident();no=ident();out=ident()
                blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':test,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
                        {'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':yes_value}},
                        {'id':no,'params':[],'body':no_body,'term':{'kind':'yield','value':no_value}}]
                blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':descriptor(yt),'entry':entry,'args':[],'blocks':blocks});return out,yt
            if kind=='CallExpr' and children:
                callee=children[0]
                if callee.get('kind')!='ImplicitCastExpr' or callee.get('castKind')!='FunctionToPointerDecay' or len(callee.get('inner',[]))!=1: fail('UNSUPPORTED_FEATURE','indirect C call')
                target=callee['inner'][0];target_id=target.get('referencedDecl',{}).get('id')
                if target.get('kind')!='DeclRefExpr' or target_id not in signatures: fail('UNRESOLVED_BINDING','C call target')
                call_id,expected,ret=signatures[target_id];args=[]
                if len(children)-1!=len(expected): fail('INVALID_PROGRAM','C argument count')
                for source,want in zip(children[1:],expected):
                    if want.startswith('scalarref:'):
                        if source.get('valueCategory')!='lvalue': fail('UNSUPPORTED_FEATURE','C++ scalar reference argument')
                        args.append((scalar_reference(source,want[10:],region),want));continue
                    if want.startswith('refalias:') and (source.get('valueCategory')!='lvalue' or not frame_addressable(source)): fail('UNSUPPORTED_FEATURE','C++ reference argument lifetime')
                    value,t=expr(source,region,depth+1)
                    if want.startswith('refalias:') and t=='struct:'+want[9:]: t=want
                    args.append((value,t))
                if [t for _,t in args]!=expected: fail('UNSUPPORTED_FEATURE','C argument conversion')
                args=[(copy_struct(v,t,region),t) for v,t in args]
                if ret=='unit': region.append({'op':'callUnit','callee':call_id,'args':[v for v,_ in args]});return None,'unit'
                value=ident();region.append({'op':'call','id':value,'callee':call_id,'args':[v for v,_ in args]});return value,ret
            if kind=='UnaryOperator' and n.get('opcode')=='-' and len(children)==1 and children[0].get('kind')=='IntegerLiteral':
                n=dict(children[0]);n['value']='-'+n['value'];kind='IntegerLiteral';typename=n.get('type',{}).get('qualType')
            elif kind=='UnaryOperator' and n.get('opcode') in ('+','-') and len(children)==1:
                value,t=expr(children[0],region,depth+1)
                if t in ('f32','f64') and mapping.get(typename)==t:
                    if n['opcode']=='+': return value,t
                    result=ident();region.append({'op':'f64Neg','id':result,'value':value});return result,t
                if t not in ('i32','i64') or mapping.get(typename)!=t: fail('UNSUPPORTED_FEATURE','C unary arithmetic')
                if n['opcode']=='+': return value,t
                zero=ident();region.append({'op':'const','id':zero,'type':{'kind':t},'value':'0'});return checked_signed(zero,value,t,'-',region)
            if kind=='CXXBoolLiteralExpr' and typename=='bool':
                value=ident();region.append({'op':'const','id':value,'type':{'kind':'bool'},'value':n['value']});return value,'bool'
            if kind=='FloatingLiteral' and typename in ('float','double'):
                try: number=float(n['value'])
                except (KeyError,ValueError,OverflowError): fail('UNSUPPORTED_FEATURE','C floating literal')
                if not math.isfinite(number): fail('UNSUPPORTED_FEATURE','C nonfinite floating literal')
                value=ident();region.append({'op':'f64','id':value,'bits':struct.pack('>d',number).hex()})
                if typename=='float': rounded=ident();region.append({'op':'f64RoundF32','id':rounded,'value':value});return rounded,'f32'
                return value,'f64'
            if kind=='IntegerLiteral' and typename in ('int','long'):
                t=mapping[typename];value=n['value'];bits=32 if t=='i32' else 64
                if not -(1<<(bits-1))<=int(value)<(1<<(bits-1)): fail('INVALID_PROGRAM','C literal range')
                vid=ident();region.append({'op':'const','id':vid,'type':{'kind':t},'value':value});return vid,t
            fail('UNSUPPORTED_FEATURE','C expression or signed arithmetic')
        def statement(n,depth=0):
            if depth>64: fail('RESOURCE_LIMIT','C control depth')
            if n.get('kind')=='CompoundStmt':
                children=n.get('inner',[])
                if len(children)!=1: fail('UNSUPPORTED_FEATURE','C block form')
                return statement(children[0],depth+1)
            region=[];children=n.get('inner',[])
            if n.get('kind')=='ReturnStmt' and not children and returns=='unit': region.append({'op':'returnUnit'})
            elif n.get('kind')=='ReturnStmt' and len(children)==1:
                value,t=expr(children[0],region)
                if t!=returns: fail('UNSUPPORTED_FEATURE','C return conversion')
                check_return_pointer(value,t,region)
                region.append({'op':'returnUnit'} if t=='unit' else {'op':'return','value':copy_struct(value,t,region)})
            elif n.get('kind')=='IfStmt' and len(children)==3:
                condition,t=expr(children[0],region,condition=True)
                if t!='bool': fail('UNSUPPORTED_FEATURE','C truthiness conversion')
                region.append({'op':'if','condition':condition,'then':statement(children[1],depth+1),'else':statement(children[2],depth+1)})
            else: fail('UNSUPPORTED_FEATURE','C statement')
            return region
        def cfg_record(n,depth=0):
            if depth>64: fail('RESOURCE_LIMIT','C CFG depth')
            kind=n.get('kind');children=n.get('inner',[])
            if kind=='CompoundStmt': return {'kind':'sequence','items':[cfg_record(x,depth+1) for x in children]}
            if kind=='DeclStmt': return {'kind':'sequence','items':[{'kind':'local','source':x} for x in children]}
            if kind in ('BreakStmt','ContinueStmt'): return {'kind':'break' if kind=='BreakStmt' else 'continue'}
            if kind=='ReturnStmt': return {'kind':'return','source':n}
            if kind=='IfStmt' and len(children) in (2,3):
                return {'kind':'if','condition':children[0],'then':cfg_record(children[1],depth+1),'else':cfg_record(children[2],depth+1) if len(children)==3 else {'kind':'sequence','items':[]}}
            if kind=='SwitchStmt':
                if len(children)!=2 or children[1].get('kind')!='CompoundStmt' or children[0].get('type',{}).get('qualType')!='int': fail('UNSUPPORTED_FEATURE','C switch form')
                name='@switch_'+ident();cases=[];pending=[children[1]]
                while pending:
                    candidate=pending.pop()
                    if candidate.get('kind') in ('GotoStmt','IndirectGotoStmt'): fail('UNSUPPORTED_FEATURE','C switch goto')
                    if candidate.get('kind')=='VarDecl' and (mapping.get(candidate.get('type',{}).get('qualType')) not in ('i32','i64','bool') or candidate.get('storageClass') is not None or candidate.get('id') in addressed or len(candidate.get('inner',[]))!=1): fail('UNSUPPORTED_FEATURE','C switch local declaration')
                    pending.extend(candidate.get('inner',[]))
                def part(node):
                    kind=node.get('kind');items=node.get('inner',[])
                    if kind=='CaseStmt':
                        if len(items)!=2: fail('UNSUPPORTED_FEATURE','C switch case range')
                        case=items[0]
                        while case.get('kind')=='ConstantExpr' and len(case.get('inner',[]))==1: case=case['inner'][0]
                        cases.append({'condition':{'synthetic':'switchEq','name':name,'case':case},'body':{'kind':'sequence','items':[]}});part(items[1]);return
                    if kind=='DefaultStmt':
                        if len(items)!=1: fail('UNSUPPORTED_FEATURE','C switch default')
                        cases.append({'condition':None,'body':{'kind':'sequence','items':[]}});part(items[0]);return
                    if not cases: fail('UNSUPPORTED_FEATURE','C statement before switch case')
                    cases[-1]['body']['items'].append(cfg_record(node,depth+1))
                for child in children[1].get('inner',[]): part(child)
                return {'kind':'sequence','items':[{'kind':'local','synthetic':'switchInit','name':name,'source':children[0]},{'kind':'switch','cases':cases,'dropNames':[name]}]}
            if kind=='WhileStmt' and len(children)==2: return {'kind':'loop','condition':children[0],'body':cfg_record(children[1],depth+1)}
            if kind=='DoStmt' and len(children)==2: return {'kind':'loop','condition':children[1],'body':cfg_record(children[0],depth+1),'postTest':True}
            if kind=='ForStmt' and len(children)==5 and not children[1]:
                init,_,test,post,body_node=children
                prefix=[] if not init else [cfg_record(init,depth+1)]
                loop={'kind':'loop','condition':test or None,'body':cfg_record(body_node,depth+1),'post':cfg_record(post,depth+1) if post else {'kind':'sequence','items':[]}}
                return {'kind':'sequence','items':prefix+[loop]}
            if kind=='BinaryOperator' and n.get('opcode')=='=': return {'kind':'local','source':n}
            if kind=='CallExpr': return {'kind':'local','source':n}
            if kind=='CompoundAssignOperator' and n.get('opcode') in ('+=','-=','*=','/=','%=') or kind=='UnaryOperator' and n.get('opcode') in ('++','--'): return {'kind':'local','source':n}
            if kind=='CXXOperatorCallExpr': return {'kind':'local','source':n}
            if kind=='NullStmt': return {'kind':'sequence','items':[]}
            fail('UNSUPPORTED_FEATURE','C CFG statement')
        def cfg_expression(n,region,local):
            current[0]=local
            if isinstance(n,dict) and n.get('synthetic')=='switchEq':
                left,t=local[n['name']];right,rt=expr(n['case'],region)
                if t!='i32' or rt!=t: fail('UNSUPPORTED_FEATURE','C switch case conversion')
                value=ident();region.append({'op':'eq','id':value,'left':left,'right':right});return value,'bool'
            if n is None:
                value=ident();region.append({'op':'const','id':value,'type':{'kind':'bool'},'value':True});return value,'bool'
            return expr(n,region,condition=True)
        def cfg_leaf(item,local,depth):
            current[0]=local;n=item['source'];kind=n.get('kind');children=n.get('inner',[]);region=[]
            if item.get('synthetic')=='switchInit':
                value,t=expr(n,region)
                if t!='i32': fail('UNSUPPORTED_FEATURE','C switch selector type')
                local[item['name']]=(value,t);return region
            if kind=='ReturnStmt':
                if not children and returns=='unit': return [{'op':'returnUnit'}]
                if len(children)!=1: fail('UNSUPPORTED_FEATURE','C return')
                value,t=expr(children[0],region)
                if t!=returns: fail('UNSUPPORTED_FEATURE','C return conversion')
                check_return_pointer(value,t,region)
                region.append({'op':'returnUnit'} if t=='unit' else {'op':'return','value':copy_struct(value,t,region)});return region
            if kind=='CallExpr':
                expr(n,region);return region
            if kind=='VarDecl':
                typ=mapping.get(n.get('type',{}).get('qualType'));name=n.get('id')
                if typ is None or not isinstance(name,str) or name in local or len(children)!=1 or n.get('storageClass') is not None: fail('UNSUPPORTED_FEATURE','C local declaration')
                if typ.startswith('refalias:'):
                    source=children[0]
                    if source.get('valueCategory')!='lvalue' or not frame_addressable(source): fail('UNSUPPORTED_FEATURE','C++ reference binding lifetime')
                    value,t=expr(source,region)
                    if t!='struct:'+typ[9:]: fail('UNSUPPORTED_FEATURE','C++ reference binding type')
                    local[name]=(value,typ);return region
                if typ.startswith('scalarref:'):
                    if children[0].get('valueCategory')!='lvalue': fail('UNSUPPORTED_FEATURE','C++ scalar reference binding')
                    local[name]=(scalar_reference(children[0],typ[10:],region),typ);return region
                if name in addressed_arrays:
                    if not typ.startswith('array:') or children[0].get('kind')!='InitListExpr': fail('UNSUPPORTED_FEATURE','C addressed array initialization')
                    value,t=array_init(children[0],typ,region,boxed=True)
                else: value,t=expr(children[0],region)
                if t!=typ and not (name in addressed_arrays and t=='cell'+typ): fail('UNSUPPORTED_FEATURE','C local conversion')
                if name in addressed:
                    cell=ident();region.append({'op':'alloc','id':cell,'class':cell_classes[t],'fields':{'value':value}});local[name]=(cell,'cell:'+t)
                else: local[name]=(copy_struct(value,t,region),t)
                if name in frame_fields: region.append({'op':'store','object':frame_id,'field':frame_fields[name][0],'value':local[name][0]})
                return region
            if array_pointer_mode and kind in ('CompoundAssignOperator','UnaryOperator') and n.get('opcode') in ('+=','-=','++','--') and children and children[0].get('kind')=='DeclRefExpr':
                ref=children[0].get('referencedDecl',{}).get('id');stored=local.get(ref)
                if stored and stored[1].startswith('scalarptr:'):
                    pointer,pt=stored
                    if n['opcode'] in ('++','--'):
                        delta=ident();region.append({'op':'const','id':delta,'type':{'kind':'i64'},'value':'1' if n['opcode']=='++' else '-1'});dt='i64'
                    else:
                        delta,dt=expr(children[1],region)
                        if dt not in ('i32','i64'): fail('UNSUPPORTED_FEATURE','C pointer increment type')
                        if n['opcode']=='-=': zero=ident();region.append({'op':'const','id':zero,'type':{'kind':dt},'value':'0'});delta,_=checked_signed(zero,delta,dt,'-',region)
                    local[ref]=pointer_step(pointer,pt,delta,dt,region);return region
            if kind in ('CompoundAssignOperator','UnaryOperator') and n.get('opcode') in ('+=','-=','*=','/=','%=','++','--'):
                target=children[0] if children else {}
                while target.get('kind')=='ParenExpr' and len(target.get('inner',[]))==1: target=target['inner'][0]
                target=direct_array_dereference(target) or target
                ref=target.get('referencedDecl',{}).get('id')
                sink=None
                if target.get('kind')=='DeclRefExpr' and ref in local:
                    original,stored_kind=local[ref];t=stored_kind.split(':',1)[1] if stored_kind.startswith(('cell:','scalarref:')) else stored_kind
                    if stored_kind.startswith(('cell:','scalarref:')): sink=(original,'value')
                elif target.get('kind')=='UnaryOperator' and target.get('opcode')=='*' and len(target.get('inner',[]))==1:
                    obj,pt=expr(target['inner'][0],region)
                    if not pt.startswith('scalarptr:'): fail('UNSUPPORTED_FEATURE','C arithmetic pointer target')
                    guard_pointer(obj,pt,region);t=pt[10:];sink=(obj,None,'address') if array_pointer_mode else (obj,'value')
                elif target.get('kind')=='MemberExpr' and len(target.get('inner',[]))==1:
                    obj,member=field_location(target,region);t=member[1]
                    if member[3]:
                        cell=ident();region.append({'op':'load','id':cell,'object':obj,'field':member[0]});sink=(cell,'value')
                    else: sink=(obj,member[0])
                elif target.get('kind')=='ArraySubscriptExpr':
                    array,index,t,boxed,_=array_location(target,region)
                    if boxed:
                        cell=ident();region.append({'op':'arrayLoad','id':cell,'array':array,'index':index});sink=(cell,'value')
                    else: sink=(array,index,'array')
                else: fail('UNSUPPORTED_FEATURE','C arithmetic assignment target')
                if t not in ('i32','i64','f32','f64'): fail('UNSUPPORTED_FEATURE','C arithmetic assignment target')
                if sink is not None:
                    left=ident();region.append({'op':'arrayLoad','id':left,'array':sink[0],'index':sink[1]} if len(sink)==3 and sink[2]=='array' else {'op':'addressLoad','id':left,'address':sink[0]} if len(sink)==3 and sink[2]=='address' else {'op':'load','id':left,'object':sink[0],'field':sink[1]})
                else: left=original
                operator='+' if n['opcode']=='++' else '-' if n['opcode']=='--' else n['opcode'][0]
                if n['opcode'] in ('++','--'):
                    if len(children)!=1: fail('UNSUPPORTED_FEATURE','C increment')
                    right=ident();region.append({'op':'f64','id':right,'bits':'3ff0000000000000'} if t in ('f32','f64') else {'op':'const','id':right,'type':{'kind':t},'value':'1'})
                else:
                    if len(children)!=2: fail('UNSUPPORTED_FEATURE','C compound assignment')
                    right,rt=expr(children[1],region)
                    if rt!=t or n.get('computeResultType',{}).get('qualType')!=target.get('type',{}).get('qualType'): fail('UNSUPPORTED_FEATURE','C compound assignment conversion')
                if t in ('f32','f64'):
                    if operator not in ('+','-','*','/'): fail('UNSUPPORTED_FEATURE','C floating compound operator')
                    value=ident();region.append({'op':{'+':'f64Add','-':'f64Sub','*':'f64Mul','/':'f64DivIEEE'}[operator],'id':value,'left':left,'right':right})
                    if t=='f32': rounded=ident();region.append({'op':'f64RoundF32','id':rounded,'value':value});value=rounded
                else: value,_=(checked_signed if operator in ('+','-') else checked_product_or_division)(left,right,t,operator,region)
                if sink is not None: region.append({'op':'arrayStore','array':sink[0],'index':sink[1],'value':value} if len(sink)==3 and sink[2]=='array' else {'op':'addressStore','address':sink[0],'value':value} if len(sink)==3 and sink[2]=='address' else {'op':'store','object':sink[0],'field':sink[1],'value':value})
                else: local[ref]=(value,t)
                return region
            if kind=='CXXOperatorCallExpr' and len(children)==3:
                callee,target,rhs=children
                callee_children=callee.get('inner',[]);rhs_children=rhs.get('inner',[])
                if callee.get('kind')!='ImplicitCastExpr' or callee.get('castKind')!='FunctionToPointerDecay' or len(callee_children)!=1 or callee_children[0].get('referencedDecl',{}).get('id') not in copy_assignments or target.get('kind')!='DeclRefExpr' or rhs.get('kind')!='ImplicitCastExpr' or rhs.get('castKind')!='NoOp' or len(rhs_children)!=1: fail('UNSUPPORTED_FEATURE','C++ struct copy assignment')
                ref=target.get('referencedDecl',{}).get('id')
                if ref not in local or not local[ref][1].startswith(('struct:','refalias:')): fail('UNSUPPORTED_FEATURE','C++ struct assignment target')
                value,t=expr(rhs_children[0],region)
                target_kind=local[ref][1];expected_kind='struct:'+target_kind[9:] if target_kind.startswith('refalias:') else target_kind
                if t!=expected_kind: fail('UNSUPPORTED_FEATURE','C++ struct assignment type')
                assign_struct(local[ref][0],value,t,region);return region
            if kind=='BinaryOperator' and n.get('opcode')=='=' and len(children)==2:
                target=children[0]
                while target.get('kind')=='ParenExpr' and len(target.get('inner',[]))==1: target=target['inner'][0]
                target=direct_array_dereference(target) or target
                ref=target.get('referencedDecl',{}).get('id')
                if array_pointer_mode and target.get('kind')=='ArraySubscriptExpr' and len(target.get('inner',[]))==2 and target['inner'][0].get('castKind')!='ArrayToPointerDecay':
                    base,index_node=target['inner'];pointer,pt=expr(base,region);index,it=expr(index_node,region);pointer,pt=pointer_step(pointer,pt,index,it,region);value,t=expr(children[1],region)
                    if t!=pt[10:]: fail('UNSUPPORTED_FEATURE','C pointer subscript assignment type')
                    region.append({'op':'addressStore','address':pointer,'value':value});return region
                if target.get('kind')=='ArraySubscriptExpr':
                    array,index,element,boxed,_=array_location(target,region);value,t=expr(children[1],region)
                    if t!=element: fail('UNSUPPORTED_FEATURE','C array assignment conversion')
                    if boxed:
                        cell=ident();region.extend([{'op':'arrayLoad','id':cell,'array':array,'index':index},{'op':'store','object':cell,'field':'value','value':value}])
                    else: region.append({'op':'arrayStore','array':array,'index':index,'value':value})
                    return region
                if target.get('kind')=='MemberExpr' and len(target.get('inner',[]))==1:
                    obj,member=field_location(target,region)
                    value,value_type=expr(children[1],region)
                    if value_type!=member[1]: fail('UNSUPPORTED_FEATURE','C struct assignment conversion')
                    if member[3]:
                        cell=ident();region.extend([{'op':'load','id':cell,'object':obj,'field':member[0]},{'op':'store','object':cell,'field':'value','value':value}])
                    elif value_type.startswith('struct:'):
                        nested=ident();region.append({'op':'load','id':nested,'object':obj,'field':member[0]});assign_struct(nested,value,value_type,region)
                    else: region.append({'op':'store','object':obj,'field':member[0],'value':value})
                    return region
                if target.get('kind')=='UnaryOperator' and target.get('opcode')=='*':
                    target_children=target.get('inner',[])
                    if len(target_children)!=1: fail('UNSUPPORTED_FEATURE','C pointer assignment')
                    obj,pt=expr(target_children[0],region)
                    if not is_pointer(pt): fail('UNSUPPORTED_FEATURE','C pointer assignment')
                    guard_pointer(obj,pt,region);value,value_type=expr(children[1],region)
                    if pt.startswith('scalarptr:') and value_type==pt[10:]:
                        if array_pointer_mode: region.append({'op':'addressStore','address':obj,'value':value})
                        else: region.append({'op':'store','object':obj,'field':'value','value':value})
                        return region
                    if pt.startswith('ptr:') and value_type=='struct:'+pt[4:]: assign_struct(obj,value,value_type,region);return region
                    fail('UNSUPPORTED_FEATURE','C pointer assignment type')
                if target.get('kind')!='DeclRefExpr' or ref not in local: fail('UNSUPPORTED_FEATURE','C local assignment')
                value,t=expr(children[1],region)
                stored_kind=local[ref][1]
                if stored_kind.startswith('refalias:'):
                    if t!='struct:'+stored_kind[9:]: fail('UNSUPPORTED_FEATURE','C++ reference assignment conversion')
                    assign_struct(local[ref][0],value,t,region);return region
                if stored_kind.startswith(('cell:','scalarref:')):
                    if t!=stored_kind.split(':',1)[1]: fail('UNSUPPORTED_FEATURE','C assignment conversion')
                    region.append({'op':'store','object':local[ref][0],'field':'value','value':value});return region
                if t!=stored_kind: fail('UNSUPPORTED_FEATURE','C assignment conversion')
                if t.startswith('struct:'): assign_struct(local[ref][0],value,t,region)
                else: local[ref]=(value,t)
                return region
            fail('UNSUPPORTED_FEATURE','C CFG leaf')
        pending=[body];has_loop=False
        while pending:
            item=pending.pop()
            if item.get('kind') in ('WhileStmt','DoStmt','ForStmt','SwitchStmt'): has_loop=True;break
            pending.extend(item.get('inner',[]))
        lowered=lower_cfg(cfg_record(body),scope,ident=ident,expression=cfg_expression,leaf=cfg_leaf,descriptor=descriptor) if has_loop or len(body.get('inner',[]))!=1 or returns=='unit' else statement(body)
        if returns=='unit': lowered.append({'op':'returnUnit'})
        if frame_id is not None:
            cleanup=[]
            def invalidate_record(region,obj,kind):
                for field,field_type,_,boxed in structs[kind[7:]][1]:
                    if boxed:
                        cell=ident();region.extend([{'op':'load','id':cell,'object':obj,'field':field},{'op':'addressInvalidate','base':cell}])
                    elif field_type.startswith('struct:'):
                        nested=ident();region.append({'op':'load','id':nested,'object':obj,'field':field});invalidate_record(region,nested,field_type)
            for name,kind in frame_fields.values():
                nullable=descriptor(kind);nullable['nullable']=True;array=ident();null=ident();is_null=ident()
                live_cleanup=[]
                if kind.startswith('struct:'): invalidate_record(live_cleanup,array,kind)
                else: live_cleanup.append({'op':'addressInvalidate','base':array})
                cleanup.extend([{'op':'load','id':array,'object':frame_id,'field':name},{'op':'const','id':null,'type':nullable,'value':None},{'op':'eq','id':is_null,'left':array,'right':null},{'op':'if','condition':is_null,'then':[],'else':live_cleanup}])
            lowered=[{'op':'try','body':lowered,'handlers':{},'finally':cleanup}]
        functions.append({'op':'function','id':fid,'params':params,'returns':descriptor(returns),'body':prelude+lowered})
    entry=entries[0];fid,kinds,returns=signatures[entry['id']];inputs=[{'op':'input','id':ident(),'type':descriptor(t)} for t in kinds];result=ident()
    classes=[{'id':nominal,'name':name,'fields':sorted([{'name':field,'type':descriptor('cell:'+kind if boxed else kind)} for field,kind,_,boxed in fields],key=lambda item:item['name'])} for name,(nominal,fields) in structs.items()]
    for kind,nominal in cell_classes.items():
        name='__C_cell_'+kind
        while name in structs: name='_'+name
        classes.append({'id':nominal,'name':name,'fields':[{'name':'value','type':descriptor(kind)}]})
    classes.extend(frame_classes)
    entry_setup=[];entry_args=[]
    for item,kind in zip(inputs,kinds):
        value=item['id']
        if kind.startswith('struct:'):
            probe_public(kind[7:],value,entry_setup)
            value=copy_struct(value,kind,entry_setup)
        entry_args.append(value)
    entry_call={'op':'callUnit','callee':fid,'args':entry_args} if returns=='unit' else {'op':'call','id':result,'callee':fid,'args':entry_args}
    finish={'op':'returnUnit'} if returns=='unit' else {'op':'return','value':result}
    return validate({'programId':program_id,'revision':revision,'entryName':entry['name'],'classes':sorted(classes,key=lambda item:item['id']),'instructions':pointer_definitions+functions+inputs+entry_setup+[entry_call,finish]})
