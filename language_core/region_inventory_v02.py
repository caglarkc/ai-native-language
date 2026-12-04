"""Bounded structural inventory of a validated P/0.2 program.

The inventory is an input to target selection, not a semantic proof or a
promise that a backend can lower every listed operation in every context.
"""
from collections import Counter
from .schema_v02 import materialize


def inventory(program):
    classes, instructions = materialize(program)
    operations = Counter()
    types = Counter()
    terminators = Counter()
    handlers = 0
    functions = 0
    blocks = 0

    def visit_type(t):
        types[t.kind] += 1
        if t.element is not None:
            visit_type(t.element)

    for fields in classes.values():
        for t in fields.values(): visit_type(t)

    def region(items):
        nonlocal functions, blocks, handlers
        for op in items:
            kind=op['op']; operations[kind] += 1
            if kind in ('const','input','cfg','globalLoad','globalStore',
                        'dynamicIs','dynamicUnbox','dynamicRefIs','dynamicRefUnbox'):
                visit_type(op['type'])
            if kind in ('arrayNew','dictNew'): visit_type(op['element'])
            if kind=='effectCall':
                visit_type(op['type'])
                for param in op['params']: visit_type(param)
            if kind=='function':
                functions += 1
                for param in op['params']: visit_type(param['type'])
                visit_type(op['returns']); region(op['body'])
            elif kind in ('cfg','cfgUnit'):
                blocks += len(op['blocks'])
                for block in op['blocks']:
                    for param in block['params']: visit_type(param['type'])
                    region(block['body']); terminators[block['term']['kind']] += 1
            elif kind in ('jsIteratorGuardThrow','jsIteratorGuard'): region(op['body'])
            elif kind=='stateScope':
                for slot in op['slots']: visit_type(slot['type'])
                region(op['body'])
            elif kind=='if': region(op['then']); region(op['else'])
            elif kind=='loop': region(op['condition']); region(op['body'])
            elif kind=='jsTry':
                handlers += 1
                region(op['body']); region(op['catch']); region(op['finally'])
            elif kind=='try':
                region(op['body'])
                handler_bodies=list(op['handlers'].values()) if isinstance(op['handlers'],dict) else [item['body'] for item in op['handlers']]
                handlers += len(handler_bodies)
                for body in handler_bodies: region(body)
                region(op['finally'])
    region(instructions)
    return {'semantic':'0.2', 'classes':len(classes), 'functions':functions, 'blocks':blocks,
            'operations':dict(sorted(operations.items())), 'terminators':dict(sorted(terminators.items())),
            'handlers':handlers, 'declaredTypes':dict(sorted(types.items())),
            'status':'structural-only'}
