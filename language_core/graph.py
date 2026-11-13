"""Conservative executable subset of the F02 0.1 typed graph.

External calls are rejected until dependency binding validation is implemented.
"""
import re
from .codec import fail

ID = re.compile(r'(?!0{32}$)[0-9a-f]{32}\Z')
DECIMAL = re.compile(r'(?:0|-[1-9][0-9]*|[1-9][0-9]*)\Z')
TABLES = ('modules', 'types', 'symbols', 'literals', 'operations', 'regions', 'blocks')
TERMS = {'return', 'branch', 'cond_branch'}

def _record(x, keys):
    if not isinstance(x, dict) or set(x) != set(keys): fail('INVALID_PROGRAM', 'invalid record fields')

def _id(x):
    if not isinstance(x, str) or not ID.fullmatch(x): fail('INVALID_PROGRAM', 'invalid ID')
    return x

def _name(x):
    if not isinstance(x, str) or len(x.encode('utf-8')) > 4096: fail('INVALID_PROGRAM', 'invalid name')

def _validate(p, dependencies=None):
    # Account for nested records and lists before constructing lookup tables.
    stack=[(p,0)]; count=0
    while stack:
        value,depth=stack.pop(); count+=1
        if count>1000000 or depth>128: fail('RESOURCE_LIMIT','graph size or depth')
        if isinstance(value,dict): stack.extend((v,depth+1) for v in value.values())
        elif isinstance(value,list): stack.extend((v,depth+1) for v in value)
    _record(p, ('programId', 'revision', *TABLES)); _id(p['programId']); _id(p['revision'])
    tables = {}; count = 0
    for name in TABLES:
        items = p[name]
        if not isinstance(items, list): fail('INVALID_PROGRAM', 'table must be a list')
        ids = []
        for x in items:
            if not isinstance(x, dict): fail('INVALID_PROGRAM', 'table record')
            ids.append(_id(x.get('id')))
        count += len(ids)
        if count > 1000000: fail('RESOURCE_LIMIT', 'node limit')
        if ids != sorted(set(ids)): fail('INVALID_PROGRAM', 'table IDs must be unique and sorted')
        tables[name] = dict(zip(ids, items))
    types, syms, lits, ops, regions, blocks = (tables[k] for k in ('types','symbols','literals','operations','regions','blocks'))
    def ref(table, key):
        _id(key)
        if key not in table: fail('UNRESOLVED_BINDING', 'missing reference')
        return table[key]
    def typ(key): return ref(types, key)
    def arr(x):
        if not isinstance(x, list): fail('INVALID_PROGRAM', 'expected list')
        return x
    for t in types.values():
        kind = t.get('kind')
        if kind in ('bool','i32','i64','unit'): _record(t, ('id','kind'))
        elif kind == 'function':
            _record(t, ('id','kind','params','returns'))
            for a in arr(t['params']):
                if typ(a)['kind'] in ('unit','function'): fail('INVALID_PROGRAM', 'invalid parameter type')
            if typ(t['returns'])['kind'] == 'function': fail('INVALID_PROGRAM', 'invalid return type')
        elif kind == 'ref':
            _record(t, ('id','kind','symbol','nullable')); nominal=ref(syms, t['symbol'])
            if nominal.get('kind')!='type': fail('INVALID_PROGRAM','ref nominal symbol')
            if type(t['nullable']) is not bool: fail('INVALID_PROGRAM', 'nullable must be boolean')
        else: fail('UNSUPPORTED_FEATURE', 'unsupported type')
    seen_names = {}
    for s in syms.values():
        _record(s, ('id','name','scope','type','kind')); _name(s['name']); _id(s['scope']); typ(s['type'])
        if s['kind'] not in ('module','function','parameter','local','type'): fail('UNSUPPORTED_FEATURE', 'symbol kind')
        symbol_type=typ(s['type'])['kind']
        if s['kind']=='function' and symbol_type!='function': fail('INVALID_PROGRAM','function symbol type')
        if s['kind'] in ('parameter','local') and symbol_type in ('function','unit'): fail('INVALID_PROGRAM','value symbol type')
        if s['scope'] not in tables['modules'] and (s['scope'] not in syms or syms[s['scope']].get('kind')!='function'): fail('INVALID_PROGRAM','symbol scope')
        key=(s['scope'],s['name']); prior=seen_names.setdefault(key,[])
        if prior and (s['kind']!='function' or any(x['kind']!='function' or (typ(x['type']).get('params')==typ(s['type']).get('params')) for x in prior)): fail('INVALID_PROGRAM','duplicate scoped symbol')
        prior.append(s)
    for l in lits.values():
        _record(l, ('id','type','value')); t = typ(l['type']); k = t['kind']; v = l['value']
        if k == 'bool': valid = type(v) is bool
        elif k in ('i32','i64'):
            valid = isinstance(v,str) and bool(DECIMAL.fullmatch(v)) and len(v) <= 20
            if valid: valid = -(1 << (int(k[1:])-1)) <= int(v) < (1 << (int(k[1:])-1))
        elif k == 'ref': valid = t['nullable'] and v is None
        else: valid = False
        if not valid: fail('INVALID_PROGRAM', 'invalid literal')
    dependencies = dependencies or {}
    definitions = {}; owners = {}; externals = {}; module_imports = {}; region_owners = set(); block_owners = set(); op_owners = set(); value_ids = set()
    for m in tables['modules'].values():
        _record(m, ('id','name','imports','exports','functions')); _name(m['name'])
        module_imports[m['id']] = set()
        for imp in arr(m['imports']):
            _record(imp, ('dependency','symbol'))
            name=imp['dependency']; symbol=imp['symbol']
            if not isinstance(name,str) or name not in dependencies: fail('UNRESOLVED_BINDING','dependency')
            dep=dependencies[name]
            matches=[e for e in dep.get('exports',[]) if e.get('symbol')==symbol]
            if len(matches)!=1: fail('UNRESOLVED_BINDING','dependency export')
            e=matches[0]; _record(e,('symbol','type','effects')); sym=ref(syms,symbol)
            if sym['kind']!='function' or sym['type']!=e['type'] or typ(e['type'])['kind']!='function': fail('INVALID_PROGRAM','external signature')
            effects=arr(e['effects'])
            if not effects or len(set(effects))!=len(effects) or any(x not in ('pure','mutation','io','throw') for x in effects) or ('pure' in effects and len(effects)!=1): fail('UNSUPPORTED_FEATURE','external effect')
            if symbol in externals and externals[symbol]!=e: fail('CONFLICT','ambiguous external export')
            if symbol in module_imports[m['id']]: fail('INVALID_PROGRAM','duplicate import')
            externals[symbol]=e; module_imports[m['id']].add(symbol)
        for e in arr(m['exports']):
            s = ref(syms,e)
            if s['scope'] != m['id']: fail('INVALID_PROGRAM', 'export scope')
        if len(set(m['exports'])) != len(m['exports']): fail('INVALID_PROGRAM', 'duplicate export')
        for f in arr(m['functions']):
            _record(f, ('symbol','entry','regions')); s = ref(syms, f['symbol']); ft = typ(s['type'])
            if s['kind'] != 'function' or s['scope'] != m['id'] or ft['kind'] != 'function' or f['symbol'] in definitions: fail('INVALID_PROGRAM', 'function definition')
            rs = arr(f['regions'])
            if len(rs) != 1: fail('UNSUPPORTED_FEATURE', 'nested or multiple regions')
            reg = ref(regions,rs[0]);
            if rs[0] in region_owners: fail('INVALID_PROGRAM', 'region ownership')
            region_owners.add(rs[0]); b_ids = arr(reg['blocks']); _record(reg, ('id','blocks'))
            if len(b_ids)>1024: fail('RESOURCE_LIMIT','function block limit')
            if not b_ids or f['entry'] not in b_ids or len(set(b_ids)) != len(b_ids): fail('INVALID_PROGRAM', 'entry or blocks')
            definitions[f['symbol']] = (f, ft, set(b_ids)); owners[f['symbol']] = m['id']
            for bid in b_ids:
                b = ref(blocks,bid)
                if bid in block_owners: fail('INVALID_PROGRAM', 'block ownership')
                block_owners.add(bid); _record(b, ('id','parameters','operations','terminator'))
                for q in arr(b['parameters']):
                    _record(q, ('id','type')); _id(q['id']); t = typ(q['type'])
                    if t['kind'] in ('unit','function') or q['id'] in value_ids: fail('INVALID_PROGRAM', 'parameter identity or type')
                    value_ids.add(q['id'])
                for oid in arr(b['operations']) + [b['terminator']]:
                    o = ref(ops,oid)
                    if oid in op_owners: fail('INVALID_PROGRAM', 'operation ownership')
                    op_owners.add(oid); _record(o, ('id','opcode','inputs','result','attributes','regions'))
                    if arr(o['regions']): fail('UNSUPPORTED_FEATURE', 'nested operation region')
                    if not isinstance(o['attributes'],dict): fail('INVALID_PROGRAM', 'operation attributes')
                    arr(o['inputs'])
                    if o['result'] is not None:
                        _record(o['result'], ('id','type')); v = o['result']; _id(v['id']); typ(v['type'])
                        if v['id'] in value_ids: fail('INVALID_PROGRAM', 'duplicate value ID')
                        value_ids.add(v['id'])
    if region_owners != set(regions) or block_owners != set(blocks) or op_owners != set(ops): fail('INVALID_PROGRAM', 'orphan graph record')
    if set(definitions) & set(externals): fail('INVALID_PROGRAM','internal and external definition overlap')
    if {s['id'] for s in syms.values() if s['kind']=='function'} != set(definitions) | set(externals): fail('UNRESOLVED_BINDING', 'missing function definition')
    for fid, (f, ft, bids) in definitions.items():
        # A value from another reachable block is visible only when its defining
        # block dominates this block. Unreachable blocks use local definitions.
        predecessors = {bid:set() for bid in bids}
        for source in bids:
            term = ops[blocks[source]['terminator']]
            a = term['attributes']; code = term['opcode']
            targets = [a.get('target')] if code == 'branch' else [a.get('trueTarget'),a.get('falseTarget')] if code == 'cond_branch' else []
            for target in targets:
                if target in predecessors: predecessors[target].add(source)
        reachable = {f['entry']}
        while True:
            more = reachable | {b for b in bids if predecessors[b] & reachable}
            if more == reachable: break
            reachable = more
        dom = {b: ({b} if b == f['entry'] else set(reachable)) for b in reachable}
        while True:
            new = {}
            for b in reachable:
                pred = predecessors[b] & reachable
                new[b] = {b} if b == f['entry'] else {b} | (set.intersection(*(dom[x] for x in pred)) if pred else set())
            if new == dom: break
            dom = new
        definitions_by_block = {}
        for b in bids:
            definitions_by_block[b] = {q['id']:q['type'] for q in blocks[b]['parameters']}
            for oid in blocks[b]['operations']:
                result = ops[oid]['result']
                if result: definitions_by_block[b][result['id']] = result['type']
        if [x['type'] for x in blocks[f['entry']]['parameters']] != ft['params']: fail('INVALID_PROGRAM', 'entry signature')
        for bid in bids:
            b = blocks[bid]; scope = {}
            for dominating in dom.get(bid, set()) - {bid}: scope.update(definitions_by_block[dominating])
            scope.update({x['id']:x['type'] for x in b['parameters']})
            for oid in b['operations'] + [b['terminator']]:
                o = ops[oid]; code = o['opcode']; a = o['attributes']; result = o['result']; ins = o['inputs']
                if (oid == b['terminator']) != (code in TERMS): fail('INVALID_PROGRAM', 'terminator placement')
                try: it = [scope[x] for x in ins]
                except (KeyError, TypeError): fail('INVALID_PROGRAM', 'value does not dominate use')
                rt = result['type'] if result else None
                def attrs(keys): _record(a,keys)
                if code == 'const':
                    attrs(('literal',)); lit = ref(lits,a['literal'])
                    if ins or rt != lit['type']: fail('INVALID_PROGRAM', 'const signature')
                elif code in ('add','sub','mul','div','eq','lt'):
                    attrs(())
                    if len(it)!=2 or it[0]!=it[1] or result is None: fail('INVALID_PROGRAM', 'binary signature')
                    kind = typ(it[0])['kind']; out = typ(rt)['kind']
                    if code in ('add','sub','mul','div') and (kind not in ('i32','i64') or rt!=it[0]): fail('INVALID_PROGRAM', 'arithmetic type')
                    if code == 'eq' and (kind not in ('bool','i32','i64','ref') or out!='bool'): fail('INVALID_PROGRAM', 'equality type')
                    if code == 'lt' and (kind not in ('i32','i64') or out!='bool'): fail('INVALID_PROGRAM', 'comparison type')
                elif code == 'call':
                    attrs(('callee',)); callee = a['callee']
                    if callee in definitions:
                        if owners[callee] != owners[fid]: fail('UNSUPPORTED_FEATURE', 'cross-module call')
                        ct = definitions[callee][1]
                    elif callee in externals and callee in module_imports[owners[fid]]: ct=typ(externals[callee]['type'])
                    else: fail('UNRESOLVED_BINDING','callee')
                    if it != ct['params'] or (rt != ct['returns'] if typ(ct['returns'])['kind'] != 'unit' else result is not None): fail('INVALID_PROGRAM', 'call signature')
                elif code == 'return':
                    attrs(())
                    if result is not None or it != ([] if typ(ft['returns'])['kind']=='unit' else [ft['returns']]): fail('INVALID_PROGRAM', 'return signature')
                elif code in ('branch','cond_branch'):
                    attrs(('target',) if code=='branch' else ('trueTarget','falseTarget','trueCount'))
                    if result is not None: fail('INVALID_PROGRAM', 'branch result')
                    def edge(target, values):
                        if target not in bids: fail('INVALID_PROGRAM', 'branch target')
                        if values != [q['type'] for q in blocks[target]['parameters']]: fail('INVALID_PROGRAM', 'branch signature')
                    if code=='branch': edge(a['target'],it)
                    else:
                        n=a['trueCount']
                        if type(n) is not int or n<0 or not it or typ(it[0])['kind']!='bool' or n>len(it)-1: fail('INVALID_PROGRAM', 'conditional signature')
                        edge(a['trueTarget'],it[1:1+n]); edge(a['falseTarget'],it[1+n:])
                else: fail('UNSUPPORTED_FEATURE', 'unknown opcode')
                if result: scope[result['id']] = rt
    return p

def validate(p, dependencies=None):
    try:
        return _validate(p, dependencies)
    except (KeyError, TypeError, UnicodeError, RecursionError, OverflowError) as exc:
        from .codec import CoreError
        raise CoreError("INVALID_PROGRAM", "malformed graph") from exc

def run(p, function, arguments, *, dependencies=None, max_steps=100000, max_depth=128):
    if type(max_steps) is not int or not 0<=max_steps<=1000000 or type(max_depth) is not int or not 0<=max_depth<=128: fail('RESOURCE_LIMIT','execution limits')
    if not isinstance(arguments,list): fail('INVALID_FORMAT','arguments must be a list')
    _id(function)
    validate(p, dependencies)
    types = {x['id']:x for x in p['types']}; lits={x['id']:x for x in p['literals']}; ops={x['id']:x for x in p['operations']}; blocks={x['id']:x for x in p['blocks']}
    defs={f['symbol']:f for m in p['modules'] for f in m['functions']}; syms={s['id']:s for s in p['symbols']}; steps=0; trace=[]
    class Arithmetic(Exception): pass
    def invoke(fid, args, depth):
        nonlocal steps
        if depth > max_depth: fail('RESOURCE_LIMIT', 'call depth')
        if fid not in defs: fail('UNRESOLVED_BINDING', 'function')
        ft=types[syms[fid]['type']]
        if len(args)!=len(ft['params']): fail('INVALID_PROGRAM', 'argument count')
        for v,t in zip(args,ft['params']):
            k=types[t]['kind']
            if not ((k=='bool' and type(v) is bool) or (k in ('i32','i64') and type(v) is int and -(1<<(int(k[1:])-1))<=v<(1<<(int(k[1:])-1))) or (k=='ref' and v is None and types[t]['nullable'])): fail('INVALID_PROGRAM','argument type')
        bid=defs[fid]['entry']; env={}
        while True:
            b=blocks[bid]; env.update(zip((q['id'] for q in b['parameters']),args))
            for oid in b['operations']+[b['terminator']]:
                steps+=1
                if steps>max_steps: fail('RESOURCE_LIMIT','step limit')
                o=ops[oid]; code=o['opcode']; a=o['attributes']; v=[env[x] for x in o['inputs']]; trace.append(oid)
                if code=='const':
                    l=lits[a['literal']]; k=types[l['type']]['kind']; out=int(l['value']) if k in ('i32','i64') else l['value']
                elif code in ('add','sub','mul','div'):
                    if code=='div' and v[1]==0: raise Arithmetic()
                    out = v[0]+v[1] if code=='add' else v[0]-v[1] if code=='sub' else v[0]*v[1] if code=='mul' else (abs(v[0])//abs(v[1])) * (-1 if (v[0]<0) != (v[1]<0) else 1)
                    bits=int(types[o['result']['type']]['kind'][1:]); out=(out+(1<<(bits-1)))%(1<<bits)-(1<<(bits-1))
                elif code=='eq': out=v[0]==v[1]
                elif code=='lt': out=v[0]<v[1]
                elif code=='call':
                    if a['callee'] in defs: out=invoke(a['callee'],v,depth+1)
                    else:
                        # External execution is deliberately disabled until a
                        # verified effect/exception adapter is available.
                        fail('UNSUPPORTED_FEATURE','external execution adapter unavailable')
                elif code=='return': return v[0] if v else None
                elif code=='branch': bid=a['target']; args=v; break
                elif code=='cond_branch':
                    n=a['trueCount']; bid=a['trueTarget'] if v[0] else a['falseTarget']; args=v[1:1+n] if v[0] else v[1+n:]; break
                if o['result'] is not None: env[o['result']['id']]=out
    try: return {'kind':'return','value':invoke(function,arguments,1),'trace':trace}
    except Arithmetic: return {'kind':'throw','type':'java.lang.ArithmeticException','trace':trace}
