"""Experimental in-memory P 0.2 revision-checked region transactions."""
import copy
import re
import secrets
from .codec import fail
from .schema_v02 import validate
from .transactions import digest, transaction_payload

ID=re.compile(r'(?!0{32}$)[0-9a-f]{32}\Z')

def identities(value):
    result=set();stack=[value]
    while stack:
        node=stack.pop()
        if isinstance(node,dict):
            for key,v in node.items():
                defines_handler_binding = key=='bind' and set(node)=={'type','body','bind'}
                defines_iterator_output = (key=='done' and node.get('op')=='jsAsyncIteratorUnpack' or
                                           key=='present' and node.get('op')=='jsAsyncIteratorClose')
                if (key in ('id','result','catchId','programId','revision') or key=='site' and node.get('op')=='jsTemplateObject' or defines_handler_binding or defines_iterator_output) and isinstance(v,str) and ID.fullmatch(v): result.add(v)
                stack.append(v)
        elif isinstance(node,list): stack.extend(node)
    return result

class MemoryProject:
    def __init__(self,program):
        validate(program);self._active=copy.deepcopy(program);self._history={program['revision']:copy.deepcopy(program)};self._issued=identities(program);self._ledger={}
    def snapshot(self): return copy.deepcopy(self._active)
    def _commit(self,txid,expected,kind,detail,action,restore=False):
        if not isinstance(txid,str) or not ID.fullmatch(txid): fail('INVALID_FORMAT','transaction ID')
        payload=transaction_payload(self._active['programId'],kind,txid,expected,detail); h=digest(payload)
        if txid in self._ledger:
            previous,result=self._ledger[txid]
            if previous!=h: fail('CONFLICT','transaction ID reused')
            return copy.deepcopy(result)
        if expected!=self._active['revision']: fail('STALE_REVISION','revision changed')
        try: candidate=action(copy.deepcopy(self._active))
        except (KeyError,TypeError,IndexError,AttributeError) as exc:
            from .codec import CoreError
            raise CoreError('INVALID_PROGRAM','malformed transaction') from exc
        validate(candidate)
        if not restore and (identities(candidate)-identities(self._active)) & self._issued: fail('CONFLICT','historical ID reused')
        revision=secrets.token_hex(16)
        while revision=='0'*32 or revision in self._issued or revision in identities(candidate): revision=secrets.token_hex(16)
        candidate['revision']=revision;validate(candidate);self._issued.update(identities(candidate));self._history[revision]=copy.deepcopy(candidate);self._active=candidate;self._ledger[txid]=(h,copy.deepcopy(candidate));return copy.deepcopy(candidate)
    def apply(self,txid,expected,edits):
        def regions(items):
            yield items
            for op in items:
                kind=op.get('op')
                if kind in ('function','stateScope','jsIteratorGuardThrow','jsIteratorGuard'): yield from regions(op['body'])
                elif kind in ('cfg','cfgUnit'):
                    for block in op['blocks']: yield from regions(block['body'])
                elif kind=='if':
                    yield from regions(op['then']);yield from regions(op['else'])
                elif kind=='loop':
                    yield from regions(op['condition']);yield from regions(op['body'])
                elif kind=='jsTry':
                    yield from regions(op['body']);yield from regions(op['catch']);yield from regions(op['finally'])
                elif kind=='try':
                    yield from regions(op['body'])
                    handlers=op['handlers'].values() if isinstance(op['handlers'],dict) else (h['body'] for h in op['handlers'])
                    for body in handlers: yield from regions(body)
                    yield from regions(op['finally'])
        def action(p):
            if not isinstance(edits,list) or not edits: fail('INVALID_PROGRAM','edits required')
            if len(edits)>1000: fail('RESOURCE_LIMIT','0.2 edit count')
            if any(isinstance(e,dict) and e.get('kind')=='replaceProgram' for e in edits) and len(edits)!=1: fail('INVALID_PROGRAM','replaceProgram must be alone')
            for edit in edits:
                if not isinstance(edit,dict) or set(edit)!={'kind','target','expectedHash','payload'}: fail('INVALID_PROGRAM','0.2 edit fields')
                kind=edit['kind'];target=edit['target'];body=edit['payload']
                if kind=='replaceProgram':
                    if target!=p['programId'] or edit['expectedHash']!=digest(p): fail('CONFLICT','program precondition')
                    if not isinstance(body,dict) or set(body)!={'program'}: fail('INVALID_PROGRAM','program payload')
                    result=copy.deepcopy(body['program'])
                    if not isinstance(result,dict) or result.get('programId')!=p['programId'] or result.get('revision')!=p['revision']: fail('INVALID_PROGRAM','program identity')
                    p=result;continue
                if kind in ('insertRootInstruction','replaceRootInstruction','deleteRootInstruction'):
                    if target!=p['programId'] or digest(p)!=edit['expectedHash']: fail('CONFLICT','root precondition')
                    keys={'index'} if kind=='deleteRootInstruction' else {'index','instruction'}
                    if not isinstance(body,dict) or set(body)!=keys or type(body['index']) is not int: fail('INVALID_PROGRAM','root edit payload')
                    index=body['index'];limit=len(p['instructions'])
                    if not 0<=index<(limit+1 if kind=='insertRootInstruction' else limit): fail('INVALID_PROGRAM','root instruction index')
                    if kind=='deleteRootInstruction': p['instructions'].pop(index);continue
                    instruction=body['instruction']
                    if not isinstance(instruction,dict): fail('INVALID_PROGRAM','root instruction payload')
                    if kind=='replaceRootInstruction':
                        if instruction.get('id')!=p['instructions'][index].get('id'): fail('INVALID_PROGRAM','replacement identity')
                        p['instructions'][index]=copy.deepcopy(instruction)
                    else: p['instructions'].insert(index,copy.deepcopy(instruction))
                    continue
                if kind=='replaceClass':
                    found=[cls for cls in p['classes'] if cls['id']==target]
                    if len(found)!=1 or digest(found[0])!=edit['expectedHash']: fail('CONFLICT','class precondition')
                    if not isinstance(body,dict) or set(body)!={'class'} or not isinstance(body['class'],dict) or body['class'].get('id')!=target: fail('INVALID_PROGRAM','class payload')
                    p['classes'][p['classes'].index(found[0])]=copy.deepcopy(body['class']);continue
                if kind in ('replaceBlockTerminator','insertBlockInstruction','replaceBlockInstruction','deleteBlockInstruction'):
                    blocks=[block for region in regions(p['instructions']) for op in region if op.get('op') in ('cfg','cfgUnit') for block in op['blocks'] if block['id']==target]
                    if len(blocks)!=1 or digest(blocks[0])!=edit['expectedHash']: fail('CONFLICT','block precondition')
                    block=blocks[0]
                    if kind=='replaceBlockTerminator':
                        if not isinstance(body,dict) or set(body)!={'term'} or not isinstance(body['term'],dict): fail('INVALID_PROGRAM','terminator payload')
                        block['term']=copy.deepcopy(body['term']);continue
                    keys={'index'} if kind=='deleteBlockInstruction' else {'index','instruction'}
                    if not isinstance(body,dict) or set(body)!=keys or type(body['index']) is not int: fail('INVALID_PROGRAM','block edit payload')
                    index=body['index'];limit=len(block['body'])
                    if not 0<=index<(limit+1 if kind=='insertBlockInstruction' else limit): fail('INVALID_PROGRAM','block instruction index')
                    if kind=='deleteBlockInstruction': block['body'].pop(index);continue
                    instruction=body['instruction']
                    if not isinstance(instruction,dict): fail('INVALID_PROGRAM','block instruction payload')
                    if kind=='replaceBlockInstruction':
                        if instruction.get('id')!=block['body'][index].get('id'): fail('INVALID_PROGRAM','replacement identity')
                        block['body'][index]=copy.deepcopy(instruction)
                    else: block['body'].insert(index,copy.deepcopy(instruction))
                    continue
                if kind not in ('replaceInstruction','deleteInstruction','insertBeforeInstruction','insertAfterInstruction'): fail('UNSUPPORTED_FEATURE','0.2 edit kind')
                if not isinstance(target,str) or not ID.fullmatch(target): fail('INVALID_FORMAT','instruction target')
                found=[(region,index,node) for region in regions(p['instructions']) for index,node in enumerate(region) if node.get('id')==target]
                if len(found)!=1: fail('CONFLICT','instruction target')
                region,index,node=found[0]
                if digest(node)!=edit['expectedHash']: fail('CONFLICT','instruction precondition')
                if kind=='deleteInstruction':
                    if body!={}: fail('INVALID_PROGRAM','delete payload')
                    region.pop(index);continue
                if not isinstance(body,dict) or set(body)!={'instruction'} or not isinstance(body['instruction'],dict): fail('INVALID_PROGRAM','instruction payload')
                replacement=copy.deepcopy(body['instruction'])
                if kind=='replaceInstruction':
                    if replacement.get('id')!=target: fail('INVALID_PROGRAM','replacement identity')
                    region[index]=replacement
                else:
                    if not isinstance(replacement.get('id'),str) or not ID.fullmatch(replacement['id']): fail('INVALID_FORMAT','inserted instruction identity')
                    region.insert(index+(kind=='insertAfterInstruction'),replacement)
            return p
        return self._commit(txid,expected,'edit',edits,action)
    def rollback(self,txid,expected,target):
        def action(p):
            if target not in self._history: fail('INVALID_PROGRAM','snapshot not found')
            candidate=copy.deepcopy(self._history[target]);candidate['revision']=p['revision'];return candidate
        return self._commit(txid,expected,'rollback',target,action,restore=True)
