"""Shared scalar CFG lowering with explicit block parameters and loop targets."""
from .codec import fail


def flatten_sequence(items, depth=0):
    if depth>64: fail('RESOURCE_LIMIT','Scalar control depth')
    result=[]
    for item in items:
        if item.get('kind')=='sequence': result.extend(flatten_sequence(item['items'],depth+1))
        else: result.append(item)
        if len(result)>20000: fail('RESOURCE_LIMIT','Scalar control expansion')
    return result


def lower_cfg(node,initial_scope,*,ident,expression,leaf,descriptor=lambda kind:{'kind':kind},_continuation=None,_loops=(),_nesting=0,_slots=None):
    if _nesting>32: fail('RESOURCE_LIMIT','nested CFG depth')
    # Each edge carries all live scalar bindings. Unique source binding IDs
    # keep lexical block locals distinct; joins retain only incoming names.
    blocks=[];_slots={} if _slots is None else _slots
    def block_for(scope):
        if len(blocks)>=1024: fail('RESOURCE_LIMIT','Scalar CFG blocks')
        block={'id':ident(),'params':[],'body':[],'term':None};local={}
        for name,(_,kind) in scope.items():
            pid=ident();block['params'].append({'id':pid,'type':descriptor(kind)});local[name]=(pid,kind)
        blocks.append(block);return block,local
    def edge(block,target,scope,names):
        if block['term'] is not None: fail('INVALID_PROGRAM','Scalar CFG terminator')
        args=[scope[name][0] for name in names]
        if any(target is existing for existing in blocks): block['term']={'kind':'jump','target':target['id'],'args':args}
        else:
            jump={'op':'cfgJump','target':target['id'],'args':args}
            slots=[{'index':index,'slot':_slots[name]} for index,name in enumerate(names) if name in _slots]
            if slots: jump['slotArgs']=slots
            block['body'].append(jump);block['term']={'kind':'yieldUnit'}
    def compile_items(items,block,scope,continuation,loop_stack,depth=0):
        if depth>128: fail('RESOURCE_LIMIT','Scalar CFG depth')
        items=flatten_sequence(items)
        for position,item in enumerate(items):
            kind=item['kind'];tail=items[position+1:]
            if kind in ('local','globalSet','arraySet','objectSet','structWrite','effect'):
                block['body'].extend(leaf(item,scope,depth+1));continue
            if kind=='return':
                result=leaf(item,scope,depth+1)
                if item.get('cleanupOnReturn'):
                    if not result or result[-1].get('op') not in ('return','returnUnit'): fail('INVALID_PROGRAM','CFG return cleanup')
                    terminal=result.pop()
                    for loop in reversed(loop_stack):
                        if len(loop)>2 and loop[2] is not None: result.extend(leaf(loop[2],scope,depth+1))
                    result.append(terminal)
                block['body'].extend(result);block['term']={'kind':'yieldUnit'};return
            if kind=='switchExit':
                index=len(loop_stack)-1
                while index>=0 and (len(loop_stack[index])<5 or loop_stack[index][4] not in ('switch','match')): index-=1
                if index<0: fail('INVALID_PROGRAM','Scalar switch exit')
                target,names=loop_stack[index][0];edge(block,target,scope,names);return
            if kind in ('break','continue'):
                if not loop_stack: fail('INVALID_PROGRAM','Scalar loop control')
                label=item.get('label');index=len(loop_stack)-1
                if label is not None:
                    while index>=0 and (len(loop_stack[index])<4 or label not in (loop_stack[index][3] if isinstance(loop_stack[index][3],list) else [loop_stack[index][3]])): index-=1
                    if index<0: fail('UNRESOLVED_BINDING','Scalar control label')
                else:
                    while index>=0 and loop_stack[index][1] is None and not (kind=='break' and len(loop_stack[index])>4 and loop_stack[index][4]=='switch'): index-=1
                    if index<0: fail('INVALID_PROGRAM','Scalar loop control')
                if kind=='continue' and loop_stack[index][1] is None: fail('INVALID_PROGRAM','Scalar continue label')
                first=index if kind=='break' else index+1
                for loop in reversed(loop_stack[first:]):
                    if len(loop)>2 and loop[2] is not None: block['body'].extend(leaf(loop[2],scope,depth+1))
                target,names=loop_stack[index][0 if kind=='break' else 1]
                edge(block,target,scope,names);return
            if kind=='switch':
                names=list(scope);after,ats=block_for(scope);cases=item['cases']
                case_blocks=[block_for(scope) for _ in cases]
                tests=[(i,case) for i,case in enumerate(cases) if case.get('condition') is not None]
                default=next((i for i,case in enumerate(cases) if case.get('condition') is None),None)
                exhaustive=item.get('exhaustiveLast')
                if exhaustive is not None:
                    if default is not None or not tests or exhaustive!=tests[-1][0]: fail('INVALID_PROGRAM','Scalar switch exhaustiveness')
                    default=exhaustive;tests=tests[:-1]
                test_blocks=[block_for(scope) for _ in tests]
                initial=test_blocks[0][0] if test_blocks else case_blocks[default][0] if default is not None else after
                edge(block,initial,scope,names)
                for position,(index,case) in enumerate(tests):
                    current,local=test_blocks[position]
                    if case.get('prelude') is not None: current['body'].extend(leaf(case['prelude'],local,depth+1))
                    condition,t=expression(case['condition'],current['body'],local)
                    if t!='bool': fail('INVALID_PROGRAM','Scalar switch condition')
                    other=test_blocks[position+1][0] if position+1<len(tests) else case_blocks[default][0] if default is not None else after
                    matched=None
                    if case.get('afterMatch') is not None or case.get('guard') is not None:
                        matched,matched_scope=block_for(scope)
                        if case.get('afterMatch') is not None: matched['body'].extend(leaf(case['afterMatch'],matched_scope,depth+1))
                        if case.get('guard') is None: edge(matched,case_blocks[index][0],matched_scope,names)
                        else:
                            guard,gt=expression(case['guard'],matched['body'],matched_scope)
                            if gt!='bool': fail('INVALID_PROGRAM','Scalar match guard')
                            end=case.get('guardGroupEnd',index)
                            if type(end) is not int or end<index or end>=len(cases): fail('INVALID_PROGRAM','Scalar match guard group')
                            following=next((test_blocks[j][0] for j in range(position+1,len(tests)) if tests[j][0]>end),case_blocks[default][0] if default is not None else after)
                            matched_args=[matched_scope[name][0] for name in names]
                            matched['term']={'kind':'branch','condition':guard,'trueTarget':case_blocks[index][0]['id'],'trueArgs':matched_args,'falseTarget':following['id'],'falseArgs':matched_args}
                    args=[local[name][0] for name in names]
                    current['term']={'kind':'branch','condition':condition,'trueTarget':(matched if matched is not None else case_blocks[index][0])['id'],'trueArgs':args,'falseTarget':other['id'],'falseArgs':args}
                stack=loop_stack+[((after,names),None,None,item.get('label'),'switch' if item.get('unlabeledBreak',True) else 'match')]
                for index,case in enumerate(cases):
                    current,local=case_blocks[index];target=case_blocks[index+1][0] if index+1<len(cases) else after
                    compile_items([case['body']],current,local,(target,names),stack,depth+1)
                for name in item.get('dropNames',[]): ats.pop(name,None)
                compile_items(tail,after,ats,continuation,loop_stack,depth+1);return
            if kind=='labelBlock':
                names=list(scope);join,joined=block_for(scope)
                stack=loop_stack+[((join,names),None,None,item['label'])]
                compile_items([item['body']],block,scope,(join,names),stack,depth+1)
                compile_items(tail,join,joined,continuation,loop_stack,depth+1);return
            if kind=='if':
                condition,t=expression(item['condition'],block['body'],scope)
                if t!='bool': fail('INVALID_PROGRAM','Scalar condition type')
                names=list(scope);yes,ys=block_for(scope);no,ns=block_for(scope);join,joined=block_for(scope)
                args=[scope[n][0] for n in names]
                block['term']={'kind':'branch','condition':condition,'trueTarget':yes['id'],'trueArgs':args,'falseTarget':no['id'],'falseArgs':args}
                compile_items([item['then']],yes,ys,(join,names),loop_stack,depth+1)
                compile_items([item['else']],no,ns,(join,names),loop_stack,depth+1)
                compile_items(tail,join,joined,continuation,loop_stack,depth+1);return
            if kind in ('try','jsTry'):
                names=list(scope);join,joined=block_for(scope);slots=_slots;expr_fn=expression;leaf_fn=leaf;state=[]
                changed=item.get('statefulNames',names)
                slot_names=([name for name in names if name not in _slots and name in changed] if _slots else names) if item.get('stateful',False) else []
                owns_slots=bool(slot_names)
                if owns_slots:
                    slots=dict(_slots);slots.update({name:ident() for name in slot_names})
                    state=[{'id':slots[name],'type':descriptor(scope[name][1]),'initial':scope[name][0]} for name in slot_names]
                    def refresh(region,local):
                        for name in slot_names:
                            if name in local:
                                value=ident();region.append({'op':'stateGet','id':value,'slot':slots[name]});local[name]=(value,scope[name][1])
                    def expr_fn(node,region,local):
                        refresh(region,local);prior=dict(local);result=expression(node,region,local)
                        for name in slot_names:
                            if name in local and local[name]!=prior[name]: region.append({'op':'stateSet','slot':slots[name],'value':local[name][0]})
                        return result
                    def leaf_fn(node,local,level):
                        region=[];refresh(region,local);prior=dict(local);region.extend(leaf(node,local,level))
                        for name in slot_names:
                            if name in local and local[name]!=prior[name]: region.append({'op':'stateSet','slot':slots[name],'value':local[name][0]})
                        return region
                inner=lambda part,continuation: lower_cfg(part,scope,ident=ident,expression=expr_fn,leaf=leaf_fn,descriptor=descriptor,_continuation=continuation,_loops=loop_stack,_nesting=_nesting+1,_slots=slots)
                protected=inner(item['body'],(join,names))
                cleanup=inner(item.get('finally',{'kind':'sequence','items':[]}),None)
                if kind=='jsTry':
                    catch_name=item.get('catchName')
                    if not isinstance(catch_name,str) or not catch_name or catch_name in scope: fail('INVALID_PROGRAM','JavaScript catch binding')
                    catch_id=ident();catch_scope=dict(scope);catch_scope[catch_name]=(catch_id,'dynamic')
                    handler=lower_cfg(item['catch'],catch_scope,ident=ident,expression=expr_fn,leaf=leaf_fn,descriptor=descriptor,_continuation=(join,names),_loops=loop_stack,_nesting=_nesting+1,_slots=slots)
                    operation={'op':'jsTry','body':protected,'catchId':catch_id,'catch':handler,'finally':cleanup}
                else:
                    source_handlers=item.get('handlers',{})
                    if isinstance(source_handlers,dict): handlers={name:inner(body,(join,names)) for name,body in source_handlers.items()}
                    elif isinstance(source_handlers,list): handlers=[{'type':entry['type'],'body':inner(entry['body'],(join,names))} for entry in source_handlers]
                    else: fail('INVALID_PROGRAM','CFG handlers')
                    operation={'op':'try','body':protected,'handlers':handlers,'finally':cleanup}
                block['body'].append({'op':'stateScope','slots':state,'body':[operation]} if owns_slots else operation)
                block['term']={'kind':'yieldUnit'}
                compile_items(tail,join,joined,continuation,loop_stack,depth+1);return
            if kind=='loop':
                names=list(scope);header,hs=block_for(scope);body,bs=block_for(scope);post,ps=block_for(scope);after,ats=block_for(scope)
                otherwise,else_scope=block_for(scope) if 'else' in item else (after,ats)
                edge(block,body if item.get('postTest',False) else header,scope,names)
                test,t=expression(item['condition'],header['body'],hs)
                if t!='bool': fail('INVALID_PROGRAM','Scalar loop condition')
                args=[hs[n][0] for n in names]
                header['term']={'kind':'branch','condition':test,'trueTarget':body['id'],'trueArgs':args,'falseTarget':otherwise['id'],'falseArgs':args}
                completion_name=item.get('completionGuardBinding')
                completion_guard=completion_name is not None and completion_name in bs and bs[completion_name][1]=='jsuseriterator'
                stack=loop_stack+[((after,names),(post,names),None if completion_guard else item.get('breakCleanup'),item.get('labels',item.get('label')))]
                guard_name=item.get('throwGuardBinding')
                if completion_guard:
                    protected=lower_cfg(item['body'],bs,ident=ident,expression=expression,leaf=leaf,descriptor=descriptor,_continuation=(post,names),_loops=stack,_nesting=_nesting+1,_slots=_slots)
                    body['body'].append({'op':'jsIteratorGuard','iterator':bs[completion_name][0],'continueTarget':post['id'],'body':protected});body['term']={'kind':'yieldUnit'}
                elif guard_name is not None and guard_name in bs and bs[guard_name][1]=='jsuseriterator':
                    protected=lower_cfg(item['body'],bs,ident=ident,expression=expression,leaf=leaf,descriptor=descriptor,_continuation=(post,names),_loops=stack,_nesting=_nesting+1,_slots=_slots)
                    body['body'].append({'op':'jsIteratorGuardThrow','iterator':bs[guard_name][0],'body':protected});body['term']={'kind':'yieldUnit'}
                else: compile_items([item['body']],body,bs,(post,names),stack,depth+1)
                compile_items([item.get('post',{'kind':'sequence','items':[]})],post,ps,(header,names),loop_stack,depth+1)
                if 'else' in item: compile_items([item['else']],otherwise,else_scope,(after,names),loop_stack,depth+1)
                compile_items(tail,after,ats,continuation,loop_stack,depth+1);return
            fail('UNSUPPORTED_FEATURE','Scalar CFG statement')
        if continuation is None: block['term']={'kind':'yieldUnit'}
        else: edge(block,continuation[0],scope,continuation[1])
    entry,scope=block_for(initial_scope)
    compile_items([node],entry,scope,_continuation,list(_loops))
    blocks.sort(key=lambda b:b['id'])
    return [{'op':'cfgUnit','entry':entry['id'],'args':[value for value,_ in initial_scope.values()],'blocks':blocks}]
