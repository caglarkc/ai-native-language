"""Trusted MLX worker entrypoint. Must be launched only by the budget supervisor."""
import json
import os
from pathlib import Path
import sys


def main():
    if len(sys.argv)!=3 or len(sys.argv[2])!=64: raise SystemExit('trusted request and fresh budget nonce required')
    request=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    required={'model_path','messages','output_path','metrics_path','scratch_path','max_tokens','max_input_tokens','seed'}
    if set(request)!=required: raise ValueError('invalid request fields')
    scratch=Path(request['scratch_path']).resolve()
    if not scratch.is_dir(): raise ValueError('missing task scratch')
    for name in ('output_path','metrics_path'):
        path=Path(request[name])
        if not path.is_absolute() or path.parent.resolve()!=scratch or path.exists() or path.is_symlink():
            raise ValueError('artifact must be new and inside scratch')
    os.environ.clear()
    os.environ.update({'PATH':'/usr/bin:/bin','TMPDIR':str(scratch),'HF_HUB_OFFLINE':'1',
                       'TRANSFORMERS_OFFLINE':'1','PYTHONDONTWRITEBYTECODE':'1'})
    from baseline.adapters.model import run
    run(request['model_path'],request['messages'],request['output_path'],request['metrics_path'],
        max_tokens=request['max_tokens'],max_input_tokens=request['max_input_tokens'],seed=request['seed'],receipt_nonce=sys.argv[2])

if __name__=='__main__': main()
