"""Experimental shared heap and declared globals across named P/0.2 entries.

Process-local, sequential use only. Host-supplied initial values are checked;
there is no rollback, implicit source initialization or concurrency guarantee.
"""
import copy
from .codec import fail
from .multi_project_v02 import validate_collection
from .schema_v02 import materialize, _type
from .runtime_v02 import evaluate
from .values_v02 import Heap

class SharedProject:
    def __init__(self,collection,manifest,initial_values,*,max_objects=10000,max_events=100000):
        validate_collection(collection);collection=copy.deepcopy(collection)
        if not isinstance(manifest,dict) or set(manifest)!={'format','globals'} or manifest['format']!='0.1' or not isinstance(manifest['globals'],list) or not isinstance(initial_values,dict): fail('INVALID_FORMAT','global manifest')
        self._types={};self._values={};self._entries={};classes={}
        for declaration in manifest['globals']:
            if not isinstance(declaration,dict) or set(declaration)!={'name','type'}: fail('INVALID_FORMAT','global declaration')
            name=declaration['name']
            if not isinstance(name,str) or not name or len(name.encode('utf-8'))>4096 or name in self._types: fail('INVALID_FORMAT','global name')
            t=_type(declaration['type'])
            if t.kind=='unit': fail('INVALID_FORMAT','global type')
            self._types[name]=t
        if set(initial_values)!=set(self._types): fail('INVALID_FORMAT','global initial values')
        for module in collection['modules']:
            for entry in module['exports']:
                own,instructions=materialize(entry['program'])
                for name,fields in own.items():
                    if name in classes and classes[name]!=fields: fail('INCOMPATIBLE_BUNDLE','shared class conflict')
                    classes[name]=fields
                self._entries[(module['name'],entry['name'])]=(own,instructions)
                stack=[instructions]
                while stack:
                    node=stack.pop()
                    if isinstance(node,dict):
                        if node.get('op') in ('globalLoad','globalStore') and self._types.get(node['name'])!=node['type']: fail('INCOMPATIBLE_BUNDLE','global contract')
                        stack.extend(node.values())
                    elif isinstance(node,list): stack.extend(node)
        self.heap=Heap(max_objects=max_objects,max_events=max_events)
        for name,fields in classes.items(): self.heap.define_class(name,fields)
        for name,t in self._types.items():
            if t.kind=='ref' and t.nominal not in classes: fail('UNRESOLVED_BINDING','global class')
            self.heap._check(t,initial_values[name]);self._values[name]=initial_values[name]
    def read(self,name,t):
        if self._types.get(name)!=t: fail('INCOMPATIBLE_BUNDLE','global contract')
        self.heap._log(('global_load',name));return self._values[name]
    def write(self,name,t,value):
        if self._types.get(name)!=t: fail('INCOMPATIBLE_BUNDLE','global contract')
        self.heap._check(t,value);self.heap._log(('global_store',name));self._values[name]=value
    def run(self,module,name,*,arguments=None,max_steps=100000):
        if (module,name) not in self._entries: fail('UNRESOLVED_BINDING','public entry')
        classes,instructions=self._entries[(module,name)];before=len(self.heap.events())
        result,events=evaluate(classes,instructions,arguments=arguments,max_steps=max_steps,_shared_state=self)
        return result,events[before:]
    def globals(self): return copy.deepcopy(self._values)
