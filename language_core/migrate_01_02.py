"""Stage a conservative 0.1 -> 0.2 semantic migration candidate.

The candidate is not an approved lossless migration: the report must be retained
and independent graph, symbol, trace and behavior oracles must validate it before
activation. Unsupported P is rejected, never converted through source text.
"""
import copy
import re
import secrets
from .codec import canonical, fail
from .graph import validate as validate_01
from .schema_v02 import validate as validate_02
from .transactions import digest

ID=re.compile(r'(?!0{32}$)[0-9a-f]{32}\Z')

def stage(program, entry_symbol):
    validate_01(program)
    types={x['id']:x for x in program['types']};symbols={x['id']:x for x in program['symbols']};literals={x['id']:x for x in program['literals']};ops={x['id']:x for x in program['operations']};blocks={x['id']:x for x in program['blocks']};regions={x['id']:x for x in program['regions']}
    definitions={f['symbol']:f for m in program['modules'] for f in m['functions']}
    if not isinstance(entry_symbol,str) or entry_symbol not in definitions: fail('UNRESOLVED_BINDING','migration entry')
    if any(m['imports'] for m in program['modules']): fail('UNSUPPORTED_FEATURE','migration external imports')
    if any(s['kind']!='function' for s in program['symbols']): fail('UNSUPPORTED_FEATURE','migration symbol kind')
    if any(t['kind']=='ref' for t in program['types']): fail('UNSUPPORTED_FEATURE','migration reference type')
    used=set();stack=[program]
    while stack:
        item=stack.pop()
        if isinstance(item,str) and ID.fullmatch(item): used.add(item)
        elif isinstance(item,list): stack.extend(item)
        elif isinstance(item,dict): stack.extend(item.values())
    def fresh():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in used: used.add(value);return value
    def typ(identifier):
        kind=types[identifier]['kind']
        if kind not in ('bool','i32','i64','unit'): fail('UNSUPPORTED_FEATURE','migration value type')
        return {'kind':kind}
    target_functions=[];operation_map=[];region_map=[];alias_map=[]
    value_types={}
    for block in program['blocks']:
        for param in block['parameters']: value_types[param['id']]=param['type']
    for operation in program['operations']:
        if operation['result'] is not None: value_types[operation['result']['id']]=operation['result']['type']
    for fid,f in definitions.items():
        signature=types[symbols[fid]['type']];param_types=[typ(x) for x in signature['params']];result_type=typ(signature['returns']);params=[{'id':fresh(),'type':t} for t in param_types];cfgid=fresh();source_region=regions[f['regions'][0]];target_blocks=[]
        block_ids=source_region['blocks'];definitions_by_block={};uses={};successors={}
        for bid in block_ids:
            block=blocks[bid];defined={q['id'] for q in block['parameters']};refs=set()
            for oid in block['operations']+[block['terminator']]:
                operation=ops[oid];refs.update(operation['inputs'])
                if operation['result'] is not None: defined.add(operation['result']['id'])
            definitions_by_block[bid]=defined;uses[bid]=refs-defined;term=ops[block['terminator']]
            successors[bid]=[term['attributes']['target']] if term['opcode']=='branch' else [term['attributes']['trueTarget'],term['attributes']['falseTarget']] if term['opcode']=='cond_branch' else []
        live={bid:set(uses[bid]) for bid in block_ids}
        while True:
            changed=False
            for bid in block_ids:
                needed=uses[bid] | (set().union(*(live[s] for s in successors[bid]))-definitions_by_block[bid] if successors[bid] else set())
                if needed!=live[bid]: live[bid]=needed;changed=True
            if sum(map(len,live.values()))>100000: fail('RESOURCE_LIMIT','migration live value limit')
            if not changed: break
        if live[f['entry']]: fail('UNSUPPORTED_FEATURE','entry has external values')
        aliases={bid:{value:fresh() for value in sorted(live[bid])} for bid in block_ids}
        for bid in block_ids:
            block=blocks[bid];body=[]
            def mapped(value): return aliases[bid].get(value,value)
            def edge(target,args): return [mapped(x) for x in args]+[mapped(x) for x in sorted(live[target])]
            alias_map.extend({'block':bid,'sourceValue':source,'targetParameter':target} for source,target in aliases[bid].items())
            for oid in block['operations']:
                op=ops[oid];result=op['result']
                code=op['opcode'];rid=result['id'] if result is not None else None
                if result is None and code!='call': fail('UNSUPPORTED_FEATURE','migration unit operation')
                if code=='const':
                    lit=literals[op['attributes']['literal']];target={'op':'const','id':rid,'type':typ(lit['type']),'value':lit['value']}
                elif code in ('add','sub','mul','div','eq','lt'): target={'op':code,'id':rid,'left':mapped(op['inputs'][0]),'right':mapped(op['inputs'][1])}
                elif code=='call': target=({'op':'call','id':rid,'callee':op['attributes']['callee'],'args':[mapped(x) for x in op['inputs']]} if rid is not None else {'op':'callUnit','callee':op['attributes']['callee'],'args':[mapped(x) for x in op['inputs']]})
                else: fail('UNSUPPORTED_FEATURE','migration operation')
                body.append(target);operation_map.append({'sourceOperation':oid,'targetValue':rid,'sourceLiteral':op['attributes']['literal'] if code=='const' else None})
            terminal=ops[block['terminator']];code=terminal['opcode'];attributes=terminal['attributes'];inputs=terminal['inputs']
            if code=='return':
                if not inputs: term={'kind':'yieldUnit'}
                elif len(inputs)==1: term={'kind':'yield','value':mapped(inputs[0])}
                else: fail('INVALID_PROGRAM','migration return')
            elif code=='branch': term={'kind':'jump','target':attributes['target'],'args':edge(attributes['target'],inputs)}
            elif code=='cond_branch':
                n=attributes['trueCount'];term={'kind':'branch','condition':mapped(inputs[0]),'trueTarget':attributes['trueTarget'],'trueArgs':edge(attributes['trueTarget'],inputs[1:1+n]),'falseTarget':attributes['falseTarget'],'falseArgs':edge(attributes['falseTarget'],inputs[1+n:])}
            else: fail('UNSUPPORTED_FEATURE','migration terminator')
            operation_map.append({'sourceOperation':terminal['id'],'targetBlock':bid,'sourceLiteral':None});target_blocks.append({'id':bid,'params':[{'id':q['id'],'type':typ(q['type'])} for q in block['parameters']]+[{'id':aliases[bid][value],'type':typ(value_types[value])} for value in sorted(live[bid])],'body':body,'term':term})
        target_blocks.sort(key=lambda x:x['id'])
        if result_type['kind']=='unit': cfg={'op':'cfgUnit','entry':f['entry'],'args':[p['id'] for p in params],'blocks':target_blocks}; ending={'op':'returnUnit'};report_cfg=f['entry']
        else: cfg={'op':'cfg','id':cfgid,'type':result_type,'entry':f['entry'],'args':[p['id'] for p in params],'blocks':target_blocks};ending={'op':'return','value':cfgid};report_cfg=cfgid
        target_functions.append({'op':'function','id':fid,'params':params,'returns':result_type,'body':[cfg,ending]});region_map.append({'sourceRegion':source_region['id'],'targetCfg':report_cfg,'function':fid})
    signature=types[symbols[entry_symbol]['type']];inputs=[{'op':'input','id':fresh(),'type':typ(t)} for t in signature['params']]
    if typ(signature['returns'])['kind']=='unit': entry=[{'op':'callUnit','callee':entry_symbol,'args':[i['id'] for i in inputs]},{'op':'returnUnit'}]
    else:
        result=fresh();entry=[{'op':'call','id':result,'callee':entry_symbol,'args':[i['id'] for i in inputs]},{'op':'return','value':result}]
    target={'programId':program['programId'],'revision':program['revision'],'classes':[],'instructions':target_functions+inputs+entry}
    validate_02(target)
    report={'sourceSemantic':'0.1','targetSemantic':'0.2','sourceHash':digest(program),'targetHash':digest(target),'entrySymbol':entry_symbol,'sourceModules':copy.deepcopy(program['modules']),'sourceTypes':copy.deepcopy(program['types']),'sourceSymbols':copy.deepcopy(program['symbols']),'sourceLiterals':copy.deepcopy(program['literals']),'operationMap':operation_map,'regionMap':region_map,'liveInAliases':alias_map,'status':'unverified','activationAllowed':False}
    return target,report

def stage_bound(program,entry_symbol,*,source_manifest,source_core,source_artifacts,target_manifest,target_core,target_artifacts,migration_artifact_hash):
    """Stage only when both core manifests and migration code bytes match."""
    import hashlib
    from pathlib import Path
    from .bundle import core_hash, resolve, validate_package
    validate_package(program,source_manifest,source_core,source_artifacts)
    resolve(target_manifest,target_core,target_artifacts,supported_semantic=('0.2',))
    actual=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    if migration_artifact_hash!=actual: fail('INTEGRITY_FAILURE','migration artifact hash')
    target,report=stage(program,entry_symbol)
    report['sourceCore']=core_hash(source_core);report['targetCore']=core_hash(target_core);report['migrationArtifact']=actual
    report['reportHash']=digest(report)
    return target,report
