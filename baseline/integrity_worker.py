"""Budget-supervised artifact preflight. It performs no model inference."""
import hashlib
import json
import os
from pathlib import Path
import sys
import stat
from baseline.model_integrity import artifact_snapshot,task_storage_bytes,verify_9b,require_task_headroom

ROOT=Path(__file__).resolve().parents[1]
TASK_ROOT=ROOT/'.agent-local/f03-t04'
MODEL_ROOT=TASK_ROOT/'model-9b'
MANIFEST=ROOT/'docs/experiments/F03-T04-model-manifest.json'


def preflight(manifest_path,proof_path,nonce,expected_digest):
    manifest_path=Path(manifest_path);proof_path=Path(proof_path)
    if manifest_path!=MANIFEST or not proof_path.is_absolute() or proof_path.parent.is_symlink() or not proof_path.parent.resolve().is_relative_to(TASK_ROOT.resolve()): raise ValueError('invalid preflight paths')
    if len(nonce)!=64 or len(expected_digest)!=64: raise ValueError('invalid preflight identity')
    fd=os.open(manifest_path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>131072: raise ValueError('unsafe manifest')
        with os.fdopen(fd,'rb',closefd=False) as f: data=f.read(131073)
    finally: os.close(fd)
    if len(data)>131072 or hashlib.sha256(data).hexdigest()!=expected_digest: raise ValueError('manifest digest mismatch')
    manifest=json.loads(data); require_task_headroom(TASK_ROOT,16*1024**2); before=artifact_snapshot(MODEL_ROOT)
    total=task_storage_bytes(TASK_ROOT); model_bytes=verify_9b(MODEL_ROOT,manifest)
    after=artifact_snapshot(MODEL_ROOT)
    if before!=after: raise RuntimeError('model artifacts changed during verification')
    result={'status':'verified','nonce':nonce,'worker_pid':os.getpid(),'manifest_sha256':expected_digest,
            'task_bytes':total,'model_bytes':model_bytes,'snapshot':after}
    out=os.open(proof_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(out,'w',encoding='utf-8') as f:
        json.dump(result,f,sort_keys=True); f.write('\n'); f.flush(); os.fsync(f.fileno())

if __name__=='__main__':
    if len(sys.argv)!=5: raise SystemExit('manifest, proof, nonce and digest required')
    try:
        preflight(*sys.argv[1:])
    except Exception as exc:
        # Preserve a bounded failure record where the caller supplied a safe new task path.
        try:
            proof=Path(sys.argv[2])
            if proof.is_absolute() and not proof.parent.is_symlink() and proof.parent.resolve().is_relative_to(TASK_ROOT.resolve()):
                require_task_headroom(TASK_ROOT,16*1024**2)
                fd=os.open(proof,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'w',encoding='utf-8') as f:
                    json.dump({'status':'failed','nonce':sys.argv[3],'worker_pid':os.getpid(),'error_type':type(exc).__name__},f)
                    f.write('\n');f.flush();os.fsync(f.fileno())
        except (OSError,ValueError): pass
        raise SystemExit(1)
