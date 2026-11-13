"""Bound the entire child process, preserving partial child and watchdog records."""
import json, subprocess, sys, time
from pathlib import Path
ledger = Path(sys.argv[1]); cmd = sys.argv[2:]; start = time.monotonic()
try:
    p = subprocess.run(cmd, timeout=570, capture_output=True, text=True)
    result = {'returncode': p.returncode, 'timeout': False, 'stdout': p.stdout, 'stderr': p.stderr}
except subprocess.TimeoutExpired as e:
    def s(x): return x.decode(errors='replace') if isinstance(x, bytes) else x
    result = {'returncode': None, 'timeout': True, 'stdout': s(e.stdout), 'stderr': s(e.stderr)}
result.update(command=cmd, process_wall_seconds_upper_bound=time.monotonic()-start)
ledger.write_text(json.dumps(result, indent=2)+'\n')
if result['timeout'] or result['returncode'] != 0: sys.exit(1)
