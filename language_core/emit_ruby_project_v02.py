"""Experimental Ruby multi-entry source using one shared project heap."""
import hashlib
from .codec import fail
from .multi_project_v02 import validate_collection, validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_ruby_v02 import emit_ruby
from .schema_v02 import materialize


def emit_ruby_project(collection):
    validate_collection(collection);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    manifest,initial=decode_initial_state(collection['state']);parts=[];names={}
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];public='Program_'+hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]
            if public in names.values(): fail('CONFLICT','public entry name collision')
            source=emit_ruby(entry['program'],global_manifest=manifest)
            if source.count('class Program\n')!=1: fail('INVALID_PROGRAM','Ruby emitter layout')
            parts.append(source.replace('class Program\n','class '+public+'\n',1));names[module['name']+'::'+entry['name']]=public
    values=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];key='['+', '.join(str(x) for x in name.encode('utf-8'))+'].pack("C*").force_encoding("UTF-8")'
        if kind=='bool': expression='true' if value else 'false'
        elif kind=='f64': expression='FloatValue.new('+str(value.bits)+')'
        elif kind=='bytes': expression='['+', '.join(str(x) for x in value.units)+']'
        elif kind=='unicode': expression='['+', '.join(str(x) for x in value.points)+']'
        elif kind in ('i32','i64','bigint'): expression=str(value)
        else: fail('UNSUPPORTED_FEATURE','Ruby project global initializer')
        values.append(key+' => '+expression)
    def rb(value): return '['+', '.join(str(x) for x in value.encode('utf-8'))+'].pack("C*").force_encoding("UTF-8")'
    classes={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own)
    api=['  def self.new_object(state,kind,fields)', '    raise ArgumentError unless fields.instance_of?(Hash)']
    allowed=[]
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in ('bool','i32','i64','bigint','f64','unicode') or t.nullable for t in fields.values()): continue
        allowed.append(cid);keys=', '.join(rb(name) for name in fields)
        api.append('    if kind=='+rb(cid)+'; raise ArgumentError unless fields.keys.sort==['+keys+'].sort; values={};')
        for name,t in fields.items(): api.append('      values['+rb(name)+']=state.check(fields.fetch('+rb(name)+'),['+rb(t.kind)+',false])')
        api.append('      return state.wrap_object(state.heap.allocate(kind,values)); end')
    api.extend(['    raise ArgumentError, "unsupported object class"','  end', '  def self.object_fields(state,token)', '    obj=state.resolve_object(token,['+', '.join(rb(cid) for cid in allowed)+']); obj.fields.transform_values { |value| value.instance_of?(Array) ? value.dup : value }', '  end'])
    first=next(iter(names.values()));factory='\nmodule ProjectFactory\n'+'\n'.join(api)+'\n  def self.new_initialized_project\n    '+first+'.new.create_project_state({'+', '.join(values)+'})\n  end\nend\n'
    return {'source':'\n'.join(parts)+factory,'public':names,'status':'unverified'}
