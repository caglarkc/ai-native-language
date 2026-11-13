"""Budgeted model artifact preflight and process-local launch ticket.

The checked manifest's remote review/provenance is a separate mandatory gate.
This ticket is not a same-user security boundary.
"""
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import stat
import sys
from baseline.integrity_worker import TASK_ROOT,MODEL_ROOT,MANIFEST
from baseline.model_integrity import artifact_snapshot,task_storage_bytes,require_task_headroom


def _read(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>limit: raise ValueError('unsafe proof or manifest')
        with os.fdopen(fd,'rb',closefd=False) as f: data=f.read(limit+1)
        if len(data)>limit: raise ValueError('oversized proof or manifest')
        return data
    finally: os.close(fd)


def _seal(secret,payload):
    return hmac.new(secret.encode(),json.dumps(payload,sort_keys=True,separators=(',',':')).encode(),hashlib.sha256).hexdigest()


def artifact_preflight(budget,ledger,*,task,arm,manifest_sha256,request_sha256,proof_path):
    if not budget.root.is_relative_to(TASK_ROOT.resolve()) or not ledger.path.is_relative_to(TASK_ROOT.resolve()): raise ValueError('budget files outside task root')
    if any(not isinstance(v,str) or len(v)!=64 or any(c not in '0123456789abcdef' for c in v) for v in (manifest_sha256,request_sha256)):
        raise ValueError('invalid digest')
    proof_path=Path(proof_path)
    if not proof_path.is_absolute() or proof_path.parent.is_symlink() or not proof_path.parent.resolve().is_relative_to(TASK_ROOT.resolve()) or proof_path.exists() or proof_path.is_symlink():
        raise ValueError('invalid proof location')
    nonce=secrets.token_hex(32)
    command=[sys.executable,'-m','baseline.integrity_worker',str(MANIFEST),str(proof_path),nonce,manifest_sha256]
    result=budget.run(ledger,command,task=task,arm=arm,kind='tool',component='model_integrity')
    if result['status']!='completed' or result['global_status']!='completed': raise RuntimeError('model preflight failed')
    proof=json.loads(_read(proof_path,131072))
    if (proof.get('status')!='verified' or proof.get('nonce')!=nonce or type(proof.get('worker_pid')) is not int
            or proof['worker_pid']!=result.get('child_pid') or proof.get('manifest_sha256')!=manifest_sha256):
        raise RuntimeError('unbound model preflight proof')
    if hashlib.sha256(_read(MANIFEST,131072)).hexdigest()!=manifest_sha256 or proof.get('snapshot')!=artifact_snapshot(MODEL_ROOT):
        raise RuntimeError('model changed after preflight')
    require_task_headroom(TASK_ROOT,16*1024**2)
    payload={'run_id':budget.run_id,'task':task,'arm':arm,'request_sha256':request_sha256,
             'manifest_sha256':manifest_sha256,'snapshot':proof['snapshot']}
    return {'payload':payload,'seal':_seal(budget._ticket_secret,payload)}


def verify_ticket(budget,ticket,*,ledger,task,arm,request_sha256):
    from baseline.sandbox.guard import require_ready
    from baseline.review_guard import require_reviewed
    require_ready(); require_reviewed()
    if not budget.root.is_relative_to(TASK_ROOT.resolve()) or not ledger.path.is_relative_to(TASK_ROOT.resolve()): raise ValueError('budget files outside task root')
    if not isinstance(ticket,dict) or set(ticket)!={'payload','seal'} or not isinstance(ticket['payload'],dict): raise ValueError('missing integrity ticket')
    p=ticket['payload']
    if not isinstance(ticket['seal'],str) or not hmac.compare_digest(ticket['seal'],_seal(budget._ticket_secret,p)):
        raise ValueError('invalid integrity ticket')
    if (p.get('run_id'),p.get('task'),p.get('arm'),p.get('request_sha256'))!=(budget.run_id,task,arm,request_sha256):
        raise ValueError('integrity ticket scope mismatch')
    if hashlib.sha256(_read(MANIFEST,131072)).hexdigest()!=p.get('manifest_sha256') or artifact_snapshot(MODEL_ROOT)!=p.get('snapshot'):
        raise RuntimeError('model artifacts or manifest changed')
    require_task_headroom(TASK_ROOT,16*1024**2)
