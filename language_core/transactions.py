"""In-memory transaction staging; not a durable WAL or production project store."""
import copy
import hashlib
import secrets
import re
from .codec import canonical, fail
from .graph import validate

def digest(obj): return hashlib.sha256(canonical(obj)).hexdigest()

def new_id(): return secrets.token_hex(16)

def identities(program):
    ids={program['programId'],program['revision']}
    for table in ('modules','types','symbols','literals','operations','regions','blocks'):
        for record in program[table]:
            ids.add(record['id'])
            if table=='operations' and record['result'] is not None: ids.add(record['result']['id'])
            if table=='blocks': ids.update(q['id'] for q in record['parameters'])
    return ids

def transaction_payload(program_id, kind, txid, expected, detail):
    ref={'projectId':program_id,'revision':expected}
    if kind=='edit':
        return {'projectId':program_id,'operation':'applyTransaction','payload':{'program':ref,'transactionId':txid,'action':{'kind':'edit','edits':detail}}}
    if kind=='rollback':
        return {'projectId':program_id,'operation':'rollback','payload':{'program':ref,'transactionId':txid,'targetRevision':detail}}
    fail('UNSUPPORTED_FEATURE','transaction action')

class MemoryProject:
    """Atomic within one process. Callers must not use this as durable storage."""
    def __init__(self, program):
        validate(program); self._active=copy.deepcopy(program); self._history={program['revision']:copy.deepcopy(program)}; self._ledger={}; self._issued=identities(program)
    def snapshot(self): return copy.deepcopy(self._active)
    def _once(self, txid, payload, expected, action, *, restoring=False):
        if not isinstance(txid,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',txid): fail('INVALID_FORMAT','transaction ID')
        h=digest(payload)
        if txid in self._ledger:
            old,result=self._ledger[txid]
            if old != h: fail('CONFLICT','transaction ID reused')
            return copy.deepcopy(result)
        if expected != self._active['revision']: fail('STALE_REVISION','revision changed')
        try: candidate=action(copy.deepcopy(self._active))
        except (KeyError,TypeError,IndexError,AttributeError) as exc:
            from .codec import CoreError
            raise CoreError('INVALID_PROGRAM','malformed transaction') from exc
        validate(candidate)
        if not restoring and (identities(candidate)-identities(self._active)) & self._issued: fail('CONFLICT','historical ID reused')
        revision=new_id()
        while revision in self._issued or revision in identities(candidate) or revision=='0'*32: revision=new_id()
        candidate['revision']=revision; validate(candidate)
        self._issued.update(identities(candidate)); self._history[revision]=copy.deepcopy(candidate); self._active=candidate
        self._ledger[txid]=(h,copy.deepcopy(candidate)); return copy.deepcopy(candidate)
    def apply(self, txid, expected, edits):
        payload=transaction_payload(self._active['programId'],'edit',txid,expected,edits)
        def perform(p):
            if not isinstance(edits,list) or not edits: fail('INVALID_PROGRAM','edits required')
            if any(isinstance(e,dict) and e.get('kind')=='replaceProgram' for e in edits) and len(edits)!=1: fail('INVALID_PROGRAM','replaceProgram must be alone')
            for e in edits:
                if not isinstance(e,dict) or set(e)!={'kind','target','expectedHash','payload'}: fail('INVALID_PROGRAM','edit fields')
                kind=e['kind']; target=e['target']; body=e['payload']
                if kind=='replaceProgram':
                    if target!=p['programId'] or e['expectedHash']!=digest(p) or not isinstance(body,dict) or set(body)!={'program'}: fail('CONFLICT','program hash or edit')
                    new=copy.deepcopy(body['program'])
                    if not isinstance(new,dict) or new.get('programId')!=p['programId'] or new.get('revision')!=p['revision']: fail('INVALID_PROGRAM','program identity')
                    p=new; continue
                if kind not in ('replaceOperation','insertOperation','deleteOperation','replaceTerminator'): fail('UNSUPPORTED_FEATURE','edit kind')
                table='blocks' if kind in ('insertOperation','replaceTerminator') else 'operations'
                record=next((x for x in p[table] if x['id']==target),None)
                if record is None or digest(record)!=e['expectedHash']: fail('CONFLICT','target hash')
                if kind=='insertOperation':
                    if not isinstance(body,dict) or set(body)!={'block','index','operation'} or body['block']!=target or type(body['index']) is not int or not 0<=body['index']<=len(record['operations']): fail('INVALID_PROGRAM','insert payload')
                    op=copy.deepcopy(body['operation']); record['operations'].insert(body['index'],op['id']); p['operations'].append(op)
                elif kind=='replaceTerminator':
                    if not isinstance(body,dict) or set(body)!={'operation'}: fail('INVALID_PROGRAM','terminator payload')
                    old=record['terminator']; op=copy.deepcopy(body['operation']); record['terminator']=op['id']; p['operations']=[x for x in p['operations'] if x['id']!=old]+[op]
                else:
                    if any(b['terminator']==target for b in p['blocks']): fail('INVALID_PROGRAM','terminator edit')
                    if kind=='deleteOperation':
                        if body!={}: fail('INVALID_PROGRAM','delete payload')
                        for b in p['blocks']:
                            if target in b['operations']: b['operations'].remove(target)
                        p['operations'].remove(record)
                    else:
                        if not isinstance(body,dict) or set(body)!={'operation'} or body['operation'].get('id')!=target: fail('INVALID_PROGRAM','replace payload')
                        p['operations'][p['operations'].index(record)]=copy.deepcopy(body['operation'])
                p['operations'].sort(key=lambda x:x['id'])
            return p
        return self._once(txid,payload,expected,perform)
    def rollback(self, txid, expected, target):
        payload=transaction_payload(self._active['programId'],'rollback',txid,expected,target)
        def perform(p):
            if target not in self._history: fail('INVALID_PROGRAM','snapshot not found')
            old=copy.deepcopy(self._history[target]); old['revision']=p['revision']; return old
        return self._once(txid,payload,expected,perform,restoring=True)

def diff(before, after):
    """Produce a deterministic replaceProgram edit; snapshots remain unchanged."""
    validate(before); validate(after)
    if before['programId']!=after['programId'] or before['revision']!=after['revision']:
        fail('CONFLICT','diff requires the same program and base revision')
    if canonical(before)==canonical(after): return []
    return [{'kind':'replaceProgram','target':before['programId'],'expectedHash':digest(before),'payload':{'program':copy.deepcopy(after)}}]
