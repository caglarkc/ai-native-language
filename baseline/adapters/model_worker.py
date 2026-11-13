"""Pinned MLX worker; runtime capability and budget nonce are mandatory."""
import hashlib
import json
import os
from pathlib import Path
import sys


def main():
    if len(sys.argv)!=6: raise SystemExit('request, task, arm, runtime permit and budget nonce required')
    request_path=Path(sys.argv[1]);task,arm=sys.argv[2:4];permit=int(sys.argv[4]);nonce=sys.argv[5]
    if len(nonce)!=64 or any(c not in '0123456789abcdef' for c in nonce):raise ValueError('invalid budget nonce')
    from baseline.integrity_worker import TASK_ROOT,MODEL_ROOT
    from baseline.launch_guard import _read
    from baseline.guard_context import worker
    if (not request_path.is_absolute() or request_path.is_symlink()
        or not request_path.parent.resolve().is_relative_to(TASK_ROOT.resolve())):raise ValueError('unsafe request path')
    raw=_read(request_path,1048576);digest=hashlib.sha256(raw).hexdigest()
    with worker(permit,role='local_model',task=task,arm=arm,request_sha256=digest,stage='runtime'):
        from baseline.sandbox.guard import require_ready
        from baseline.review_guard import require_reviewed
        from baseline.operations import _unique
        require_ready();require_reviewed()
        request=json.loads(raw,object_pairs_hook=_unique)
        required={'model_path','messages','output_path','metrics_path','scratch_path','max_tokens','max_input_tokens','seed'}
        if set(request)!=required or request['model_path']!=str(MODEL_ROOT) or type(request['seed']) is not int or request['seed']!=42 or type(request['max_tokens']) is not int or request['max_tokens']!=1024 or type(request['max_input_tokens']) is not int or request['max_input_tokens']!=4096:
            raise ValueError('invalid pinned request')
        scratch=Path(request['scratch_path']).resolve()
        if not scratch.is_dir() or not scratch.is_relative_to(TASK_ROOT.resolve()): raise ValueError('missing task scratch')
        for name in ('output_path','metrics_path'):
            path=Path(request[name])
            if not path.is_absolute() or path.parent.resolve()!=scratch or path.exists() or path.is_symlink():
                raise ValueError('artifact must be new and inside scratch')
        os.environ.clear()
        os.environ.update({'PATH':'/usr/bin:/bin','TMPDIR':str(scratch),'HF_HUB_OFFLINE':'1',
                           'TRANSFORMERS_OFFLINE':'1','PYTHONDONTWRITEBYTECODE':'1'})
        from baseline.adapters.model import run
        run(request['model_path'],request['messages'],request['output_path'],request['metrics_path'],
            max_tokens=request['max_tokens'],max_input_tokens=request['max_input_tokens'],seed=request['seed'],receipt_nonce=nonce)

if __name__=='__main__': main()
