"""Trusted staging worker; never evaluates Java or invokes a shell."""
import json
from pathlib import Path
import sys
from baseline.adapters.diff import apply_diff

if __name__=='__main__':
    if len(sys.argv)!=2: raise SystemExit('one request required')
    req=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    if set(req)!={'root','patch','allowlist','preimages'}: raise SystemExit('invalid request')
    apply_diff(req['root'],req['patch'],set(req['allowlist']),req['preimages'])
