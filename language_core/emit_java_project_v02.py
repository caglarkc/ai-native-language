"""Emit selected P entries into one Java class with a shared project heap.

This experimental API deliberately reuses the individual Java lowering and
rejects combinations whose runtime sections differ. Effect adapters are not
bound by this collection emitter.
"""
import hashlib
import re
from .codec import fail
from .emit_java_v02 import emit_java
from .multi_project_v02 import validate_collection
from .shared_project_v02 import decode_initial_state


def emit_java_project(collection):
    validate_collection(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','Java project state')
    manifest,_=decode_initial_state(collection['state'])
    prefix=None;tails=[];entries={};function_ids=set()
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'.'+entry['name']
            if key in entries: fail('CONFLICT','Java project public name')
            name='run_'+hashlib.sha256((module['name']+'\0'+entry['name']).encode('utf-8')).hexdigest()[:24]
            if name in entries.values(): fail('CONFLICT','Java project method collision')
            source=emit_java(entry['program'],global_manifest=manifest)
            lines=source.splitlines()
            marker=next((i for i,line in enumerate(lines) if re.match(r'  private static .* _f[0-9a-f]{32}\(',line) or line.startswith('  private static Object _execute(')),None)
            if marker is None or lines[-1]!='}': fail('INVALID_PROGRAM','Java project emitter structure')
            common=lines[:marker]
            if prefix is None: prefix=common
            elif prefix!=common: fail('INCOMPATIBLE_BUNDLE','Java project runtime contract')
            tail=lines[marker:-1]
            ids={match.group(1) for line in tail if (match:=re.match(r'  private static .* (_f[0-9a-f]{32})\(',line))}
            if function_ids.intersection(ids): fail('CONFLICT','Java project function identity')
            function_ids.update(ids)
            tail=[line.replace('_execute(', '_execute_'+name+'(').replace('public static Result run(', 'public static Result '+name+'(') for line in tail]
            entries[key]=name;tails.extend(tail)
    return {'source':'\n'.join(prefix+tails+['}'])+'\n','entries':entries,'status':'unverified'}
