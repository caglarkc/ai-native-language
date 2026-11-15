"""Experimental C# multi-entry source with one shared project heap."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_csharp_v02 import emit_csharp


def emit_csharp_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='Run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_csharp(entry['program'],global_manifest=manifest);match=re.search(r'\n  private static [^\n]* (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match or not source.endswith('}\n'): fail('INVALID_PROGRAM','C# emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:-2]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','C# runtime mismatch')
            ids=set(re.findall(r' (_f[0-9a-f]{32})\(',tail))
            if ids & function_ids: fail('CONFLICT','function identity collision')
            function_ids.update(ids);tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('public static Result Run(', 'public static Result '+public+'(')
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];raw=name.encode('utf-16-le');key='new string(new char[]{'+', '.join('(char)'+str(raw[i] | raw[i+1]<<8) for i in range(0,len(raw),2))+'})'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='bytes': expression='new int[]{'+', '.join(str(x) for x in value.units)+'}'
        elif kind=='unicode': expression='new int[]{'+', '.join(str(x) for x in value.points)+'}'
        elif kind=='f64': expression='new F64(0x'+format(value.bits,'016x')+'UL)'
        elif kind=='bigint': expression='System.Numerics.BigInteger.Parse("'+str(value)+'")'
        elif kind=='i32': expression='int.MinValue' if value==-(1<<31) else str(value)
        elif kind=='i64': expression='long.MinValue' if value==-(1<<63) else str(value)+'L'
        else: fail('UNSUPPORTED_FEATURE','C# project global initializer')
        values.append('    initial.Add('+key+', '+expression+');')
    init='  public static Project NewInitializedProject() { var initial=new System.Collections.Generic.Dictionary<string,object>();\n'+'\n'.join(values)+'\n    return NewProject(initial);\n  }\n'
    return {'source':prefix+'\n'.join(parts)+init+'}\n','public':names,'status':'unverified'}
