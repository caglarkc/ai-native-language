"""Budgeted remote initial request; execution remains behind existing guards."""
import hashlib
import os
from pathlib import Path
import sys
from baseline import remote_protocol
from baseline.remote_worker import ROOT, TASK_ROOT


def submit(task, arm, locators, scratch, budget, ledger, key_fd):
    from baseline.sandbox.guard import require_ready
    from baseline.review_guard import require_reviewed
    require_ready(); require_reviewed()
    scratch=Path(scratch)
    if not scratch.is_absolute() or scratch.is_symlink() or not scratch.is_dir() or not scratch.resolve().is_relative_to(TASK_ROOT.resolve()):
        raise ValueError('invalid task scratch')
    raw=remote_protocol.request(task,ROOT/'baseline/dev'/task,locators,arm)
    request=scratch/(task+'-'+arm+'-remote.request.json')
    output=scratch/(task+'-'+arm+'-remote.result.json')
    if output.exists() or output.is_symlink(): raise ValueError('result already exists')
    fd=os.open(request,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
    command=[sys.executable,'-m','baseline.remote_worker',task,arm,str(request),str(output),str(key_fd)]
    result=budget.run(ledger,command,task=task,arm=arm,kind='initial',component='remote_model',timeout=185,capability_fd=key_fd)
    if result.get('status')!='completed' or result.get('child_pid') is None:
        raise RuntimeError('remote call uncertain; budget remains blocked')
    receipt=budget.confirm_remote(ledger,result['id'],output_path=output,
                                  request_sha256=hashlib.sha256(raw).hexdigest(),worker_pid=result['child_pid'])
    return {'receipt':receipt,'supervisor':dict(result,global_status='completed'),
            'remote_gpu_seconds':None}
