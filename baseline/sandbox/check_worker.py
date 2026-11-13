"""Budget-supervised observer entry point; no model or GPU access."""
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
from baseline.sandbox.limits import observe


def execute(request_path, receipt_path, nonce, *, expected_sha256=None):
    raw=Path(request_path).read_bytes()
    if expected_sha256 is not None and hashlib.sha256(raw).hexdigest()!=expected_sha256:
        raise ValueError('request changed after capability verification')
    request=json.loads(raw)
    if set(request)!={'program','args','readable','scratch','timeout','task'}: raise ValueError('invalid observer request')
    result=observe(request['program'],request['args'],request['readable'],request['scratch'],
                   timeout=request['timeout'],rss_limit_bytes=256*1024**2,task=request['task'])
    for key in ('stdout','stderr'): result[key]=base64.b64encode(result[key]).decode('ascii')
    receipt={'nonce':nonce,'worker_pid':os.getpid(),'request_sha256':hashlib.sha256(raw).hexdigest(),'result':result}
    fd=os.open(receipt_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f:
        json.dump(receipt,f,sort_keys=True);f.flush();os.fsync(f.fileno())


if __name__=='__main__':
    if len(sys.argv)!=8: raise SystemExit('request, receipt, nonce, arm, role, stage and permit required')
    from baseline.guard_context import worker
    request_path,receipt_path,nonce,arm,role,stage,permit=sys.argv[1:]
    from baseline.launch_guard import _read
    from baseline.sandbox.profile import TASK_ROOT
    path=Path(request_path)
    if not path.is_absolute() or path.is_symlink() or not path.parent.resolve().is_relative_to(TASK_ROOT.resolve()):
        raise ValueError('observer request outside task storage')
    raw=_read(path,1048576);request=json.loads(raw);digest=hashlib.sha256(raw).hexdigest()
    with worker(int(permit),role=role,task=request['task'],arm=arm,request_sha256=digest,stage=stage):
        from baseline.sandbox.guard import require_ready
        from baseline.review_guard import require_reviewed
        require_ready();require_reviewed()
        execute(request_path,receipt_path,nonce,expected_sha256=digest)
