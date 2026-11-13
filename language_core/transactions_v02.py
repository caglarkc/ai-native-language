"""Experimental in-memory P 0.2 replaceProgram/rollback transactions."""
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
                if key in ('id','result','programId','revision') and isinstance(v,str) and ID.fullmatch(v): result.add(v)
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
        def action(p):
            if not isinstance(edits,list) or len(edits)!=1: fail('UNSUPPORTED_FEATURE','0.2 replaceProgram required')
            edit=edits[0]
            if not isinstance(edit,dict) or set(edit)!={'kind','target','expectedHash','payload'} or edit['kind']!='replaceProgram': fail('UNSUPPORTED_FEATURE','0.2 edit kind')
            if edit['target']!=p['programId'] or edit['expectedHash']!=digest(p): fail('CONFLICT','program precondition')
            body=edit['payload']
            if not isinstance(body,dict) or set(body)!={'program'}: fail('INVALID_PROGRAM','program payload')
            result=copy.deepcopy(body['program'])
            if not isinstance(result,dict) or result.get('programId')!=p['programId'] or result.get('revision')!=p['revision']: fail('INVALID_PROGRAM','program identity')
            return result
        return self._commit(txid,expected,'edit',edits,action)
    def rollback(self,txid,expected,target):
        def action(p):
            if target not in self._history: fail('INVALID_PROGRAM','snapshot not found')
            candidate=copy.deepcopy(self._history[target]);candidate['revision']=p['revision'];return candidate
        return self._commit(txid,expected,'rollback',target,action,restore=True)
