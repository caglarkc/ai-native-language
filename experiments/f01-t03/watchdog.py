"""Hard wall bound for the entire GPU-active subprocess, not GPU kernel timing."""
import json,subprocess,sys,time
from pathlib import Path
ledger=Path(sys.argv[1]); cmd=sys.argv[2:]; start=time.monotonic()
try:
 p=subprocess.run(cmd,timeout=570,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 result={'command':cmd,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'timeout':False}
except subprocess.TimeoutExpired as e:
 result={'command':cmd,'returncode':None,'stdout':(e.stdout or b'').decode(errors='replace') if isinstance(e.stdout,bytes) else e.stdout,'stderr':(e.stderr or b'').decode(errors='replace') if isinstance(e.stderr,bytes) else e.stderr,'timeout':True}
result['process_wall_seconds_upper_bound']=time.monotonic()-start; ledger.write_text(json.dumps(result,indent=2)+'\n')
