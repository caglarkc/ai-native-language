"""Experimental C/C++ multi-entry source with a project-owned shared heap."""
import hashlib
import re
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_c_v02 import emit_c


def emit_c_project(collection,*,cpp=False):
    validate_collection(collection);validate_shared_classes(collection)
    if type(cpp) is not bool: fail('INVALID_FORMAT','C++ option')
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);prefix=None;parts=[];names={};function_ids=set()
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_c(entry['program'],cpp=cpp,global_manifest=manifest);match=re.search(r'\nstatic [^\n]* (?:_f[0-9a-f]{32}|_execute)\(',source)
            if not match: fail('INVALID_PROGRAM','C emitter layout')
            head=source[:match.start()+1];tail=source[match.start()+1:]
            if prefix is None: prefix=head
            elif prefix!=head: fail('INCOMPATIBLE_BUNDLE','C runtime mismatch')
            ids=set(re.findall(r' (_f[0-9a-f]{32})\(',tail))
            if ids & function_ids: fail('CONFLICT','function identity collision')
            function_ids.update(ids);tail=tail.replace('_execute(', '_execute_'+suffix+'(').replace('Result run(', 'Result '+public+'(')
            parts.append(tail);names[module['name']+'::'+entry['name']]=public
    declarations=[];values=[];cleanup=[]
    for index,declaration in enumerate(manifest['globals']):
        value=initial[declaration['name']];kind=declaration['type']['kind']
        if kind=='bool': expression='_value_b('+('true' if value else 'false')+')'
        elif kind=='i32': expression='_value_i('+('INT32_MIN' if value==-(1<<31) else str(value))+')'
        elif kind=='i64': expression='_value_l('+('INT64_MIN' if value==-(1<<63) else str(value)+'LL')+')'
        elif kind=='f64': expression='_value_d(UINT64_C(0x'+format(value.bits,'016x')+'))'
        elif kind=='bigint':
            name='_initial'+str(index);declarations.append('  BigInt '+name+'; mpz_init('+name+'.value); if(mpz_set_str('+name+'.value, "'+str(value)+'",10)!=0) abort();');cleanup.append('  mpz_clear('+name+'.value);');expression='_value_z(&'+name+')'
        elif kind in ('bytes','unicode'):
            units=value.units if kind=='bytes' else value.points;name='_initial'+str(index)
            declarations.append('  static uint32_t '+name+'[] = {'+(', '.join(str(x)+'u' for x in units) if units else '0u')+'};')
            declarations.append('  Text '+name+'_text={'+str(len(units))+', '+name+'};');expression='_value_u(&'+name+'_text)'
        else: fail('UNSUPPORTED_FEATURE','C project global initializer')
        values.append(expression)
    link='extern "C" ' if cpp else ''
    body=('\n'.join(declarations)+'\n' if declarations else '')+('  Value values[]={'+', '.join(values)+'}; Project *p=newProject(values,'+str(len(values))+');' if values else '  Project *p=newProject(NULL,0);')+'\n'+'\n'.join(cleanup)+'\n  return p;'
    init='\n'+link+'Project *newInitializedProject(void) {\n'+body+'\n}\n'
    return {'source':prefix+'\n'.join(parts)+init,'public':names,'status':'unverified'}
