"""Build a bounded DEV model request; this module does not launch a model."""
import hashlib
import json
import os
from pathlib import Path
from baseline.inputs import FILES
from baseline.feedback import VisibleFeedback,candidate_digest
from baseline.prepare_service import prepare
from baseline.model_integrity import require_task_headroom

ROOT=Path(__file__).resolve().parents[1]
MODEL_PATH=ROOT/'.agent-local/f03-t04/model-9b'
WORKER=ROOT/'.agent-local/f01-t03/venv/bin/python'


def prepare_request(task,arm,source,scratch,attempt,budget,ledger,*,lst_classpath,visible_feedback=None):
    if task not in FILES or arm not in ('A','B') or type(attempt) is not int or not 0<=attempt<=3:
        raise ValueError('invalid generation scope')
    if attempt==0 and visible_feedback is not None: raise ValueError('initial request cannot contain feedback')
    if attempt>0 and not isinstance(visible_feedback,VisibleFeedback): raise ValueError('repair requires visible feedback')
    feedback_text=visible_feedback.render(task,arm) if visible_feedback is not None else None
    if visible_feedback is not None:
        source_path=Path(source)
        if source_path.is_symlink() or not source_path.resolve().is_relative_to((ROOT/'.agent-local/f03-t04').resolve()): raise ValueError('repair candidate outside task storage')
        if candidate_digest(task,source_path)!=visible_feedback.candidate_sha256: raise ValueError('feedback candidate mismatch')
    scratch=Path(scratch)
    if not scratch.is_absolute() or scratch.is_symlink() or not scratch.is_dir(): raise ValueError('invalid scratch')
    # The trusted coordinator supplies a new private task-owned scratch directory.
    if not scratch.resolve().is_relative_to((ROOT/'.agent-local/f03-t04').resolve()): raise ValueError('scratch outside task storage')
    require_task_headroom(ROOT/'.agent-local/f03-t04',16*1024**2)
    prefix=f'{task}-{arm}-{attempt}'
    req=scratch/(prefix+'.request.json'); output=scratch/(prefix+'.output'); receipt=scratch/(prefix+'.metrics.json')
    for path in (req,output,receipt):
        if path.exists() or path.is_symlink(): raise ValueError('generation artifacts already exist')
    messages,locators=prepare(task,arm,source,scratch,budget,ledger,lst_classpath=lst_classpath)
    if visible_feedback is not None and candidate_digest(task,source)!=visible_feedback.candidate_sha256: raise RuntimeError('candidate changed while preparing repair')
    if feedback_text is not None: messages.append({'role':'user','content':feedback_text})
    request={'model_path':str(MODEL_PATH),'messages':messages,'output_path':str(output),
             'metrics_path':str(receipt),'scratch_path':str(scratch),
             'max_tokens':1024,'max_input_tokens':4096,'seed':42}
    data=(json.dumps(request,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
    if len(data)>1048576: raise ValueError('model request exceeds bounded size')
    require_task_headroom(ROOT/'.agent-local/f03-t04',16*1024**2)
    fd=os.open(req,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f: f.write(data); f.flush(); os.fsync(f.fileno())
    return {'request_path':req,'output_path':output,'receipt_path':receipt,'request_sha256':hashlib.sha256(data).hexdigest(),
            'command':[str(WORKER),'-m','baseline.adapters.model_worker',str(req)],'locators':locators}
