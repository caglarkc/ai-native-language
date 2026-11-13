"""Bind local model setup cost to the subsequently supervised experiment."""
import hashlib,json,math
from pathlib import Path
from baseline.launch_guard import _read
from baseline.model_integrity import MODEL,REVISION,LOCAL_TASK_ROOT,REPO_ROOT
from baseline.operations import _unique

EVIDENCE=REPO_ROOT/'docs/evidence/F03-T04-local-download.json'
MANIFEST=REPO_ROOT/'docs/experiments/F03-T04-model-manifest.json'


def setup_seconds():
    """Verify reviewed evidence and task-owned status/manifest; no model load."""
    evidence=json.loads(_read(EVIDENCE,131072),object_pairs_hook=_unique)
    fields={'schema','run_id','model','revision','files','artifact_bytes','download_wall_seconds','gpu_seconds',
            'billing_amount','local_status_sha256','manifest_sha256','cache','inference_ran'}
    if not isinstance(evidence,dict) or set(evidence)!=fields:raise ValueError('invalid setup evidence')
    run=evidence['run_id'];elapsed=evidence['download_wall_seconds']
    if (not isinstance(run,str) or len(run)!=32 or any(c not in '0123456789abcdef' for c in run)
        or evidence['schema']!='1.0' or evidence['model']!=MODEL or evidence['revision']!=REVISION
        or type(evidence['files']) is not int or evidence['files']!=13
        or type(evidence['artifact_bytes']) is not int or evidence['artifact_bytes']!=5977073303
        or type(elapsed) not in (int,float) or not math.isfinite(elapsed) or not 0<elapsed<1800
        or evidence['gpu_seconds'] is not None or evidence['billing_amount'] is not None or evidence['inference_ran'] is not False):
        raise ValueError('invalid setup evidence values')
    status_path=LOCAL_TASK_ROOT/('download-'+run+'.json');status_raw=_read(status_path,131072)
    if hashlib.sha256(status_raw).hexdigest()!=evidence['local_status_sha256']:raise ValueError('download status mismatch')
    status=json.loads(status_raw,object_pairs_hook=_unique)
    if (not isinstance(status,dict) or status.get('run_id')!=run or status.get('status')!='verified_artifacts'
        or status.get('model')!=MODEL or status.get('revision')!=REVISION or status.get('bytes_complete')!=evidence['artifact_bytes']
        or status.get('files_complete')!=13 or status.get('wall_seconds')!=elapsed
        or status.get('gpu_seconds') is not None or status.get('paid_amount') is not None):raise ValueError('download status incomplete')
    manifest=_read(MANIFEST,131072)
    if hashlib.sha256(manifest).hexdigest()!=evidence['manifest_sha256']:raise ValueError('runtime manifest mismatch')
    return float(elapsed)


def require_budget(budget):
    elapsed=setup_seconds()
    if (isinstance(budget.wall_limit,bool) or not isinstance(budget.wall_limit,(int,float))
        or not math.isfinite(budget.wall_limit) or budget.wall_limit<=0 or budget.wall_limit+elapsed>1800):
        raise ValueError('experiment wall budget excludes recorded download cost')
    return elapsed


def remaining_wall_limit():
    """Return a conservative duration for creating a new GlobalBudget."""
    return math.nextafter(1800.0-setup_seconds(),0.0)
