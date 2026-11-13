"""Budget-supervised observer entry point; no model or GPU access."""
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
from baseline.sandbox.limits import observe


def execute(request_path, receipt_path, nonce):
    raw=Path(request_path).read_bytes()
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
    if len(sys.argv)!=4: raise SystemExit('request, receipt and nonce required')
    execute(*sys.argv[1:])
