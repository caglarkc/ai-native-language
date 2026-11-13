"""Budgeted, guarded DEV checks; no oracle material enters model feedback.

The trusted coordinator is serialized; same-UID modification and OS failures
remain outside this observer's guarantees. RSS is sampled, not a hard limit.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from baseline.feedback import candidate_digest
from baseline.inputs import FILES, _read
from baseline.oracles.compare import compare
from baseline.oracles.controller import CASES
from baseline.sandbox.profile import ROOT,TASK_ROOT
from baseline.visible_result import summarize


def require_ready():
    # Resolve at call time: importing this module during a test patch must not
    # capture a temporary guard override after that patch has been removed.
    from baseline.sandbox.guard import require_ready as guard
    guard()


def _scope(task,candidate,scratch,budget,ledger):
    if task not in FILES: raise ValueError('unknown task')
    candidate=Path(candidate);scratch=Path(scratch)
    root=TASK_ROOT.resolve()
    if any(not p.is_absolute() or p.is_symlink() or not p.is_dir() or not p.resolve().is_relative_to(root) for p in (candidate,scratch)):
        raise ValueError('invalid task directories')
    manifest=json.loads(ledger.db.execute("SELECT value FROM meta WHERE key='manifest'").fetchone()[0])
    arm=manifest['arm']
    if manifest['task_id']!=task or arm not in ('A','B'): raise ValueError('wrong task ledger')
    if not budget.root.is_relative_to(root) or not ledger.path.is_relative_to(root): raise ValueError('budget outside task storage')
    candidate_digest(task,candidate)
    return candidate,scratch,arm


def _prepare(task,candidate,scratch,oracle):
    run=Path(tempfile.mkdtemp(prefix='oracle-' if oracle else 'visible-',dir=scratch))
    inputs=run/'inputs';inputs.mkdir();work=run/'work';work.mkdir()
    empty=work/'empty';empty.mkdir();classes=work/'classes';classes.mkdir()
    names=(*FILES[task],)
    for name in names: (inputs/name).write_bytes(_read(candidate/name))
    extra=({'Probe.java':ROOT/'baseline/oracles'/task/'Probe.java','Launcher.java':ROOT/'baseline/oracles/Launcher.java'} if oracle
           else {'VisibleTest.java':ROOT/'baseline/dev'/task/'VisibleTest.java'})
    for name,path in extra.items(): (inputs/name).write_bytes(_read(path))
    return run,inputs,work,empty,classes,[str(inputs/name) for name in (*names,*extra)]


def _invoke(task,arm,run,inputs,work,budget,ledger,program,args,timeout,comment_id=None,evidence_stage='remote'):
    nonce=secrets.token_hex(32)
    request={'program':program,'args':args,'readable':[str(inputs)],'scratch':str(work),'timeout':timeout,'task':task}
    raw=json.dumps(request,sort_keys=True,separators=(',',':')).encode()
    req=run/(nonce+'.request.json');receipt=run/(nonce+'.receipt.json')
    fd=os.open(req,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f: f.write(raw);f.flush();os.fsync(f.fileno())
    component='oracle' if run.name.startswith('oracle-') else 'visible_test'
    command=[sys.executable,'-m','baseline.sandbox.check_worker',str(req),str(receipt),nonce]
    permit=None
    try:
        options={}
        if comment_id is not None:
            from baseline.remote_capability import issue
            permit=issue(comment_id,role=component,task=task,arm=arm,request_sha256=hashlib.sha256(raw).hexdigest(),stage=evidence_stage)
            command.extend([arm,component,evidence_stage,str(permit)]);options['permit_fd']=permit
        result=budget.run(ledger,command,task=task,arm=arm,kind='tool',component=component,timeout=timeout+3,**options)
    finally:
        if permit is not None:os.close(permit)
    if result.get('status')!='completed' or result.get('global_status')!='completed': raise RuntimeError('observer process or accounting failed')
    try:
        data=json.loads(_read(receipt))
        if set(data)!={'nonce','worker_pid','request_sha256','result'} or data['nonce']!=nonce or data['worker_pid']!=result['child_pid'] or data['request_sha256']!=hashlib.sha256(raw).hexdigest(): raise ValueError('observer receipt identity')
        observed=data['result']
        for key in ('stdout','stderr'):
            observed[key]=base64.b64decode(observed[key],validate=True)
            if len(observed[key])>16384: raise ValueError('observer output exceeded limit')
        status=observed['status'];code=observed['exit_code']
        # A timeout cannot pass, regardless of a race at process exit. Unknown,
        # interrupted and resource-limit results require investigation, not repair.
        if type(code) is not int or not ((status=='completed' and code==0)
                                         or (status=='failed' and code!=0)
                                         or status=='timeout'):
            raise ValueError('inconsistent or incomplete observer status')
        return observed
    except (OSError,ValueError,TypeError,KeyError) as e: raise RuntimeError('invalid observer receipt') from e


def run_visible(task,candidate,scratch,budget,ledger,*,comment_id=None,evidence_stage='remote'):
    require_ready()
    candidate,scratch,arm=_scope(task,candidate,scratch,budget,ledger);digest=candidate_digest(task,candidate)
    run,inputs,work,empty,classes,sources=_prepare(task,candidate,scratch,False)
    compile_result=_invoke(task,arm,run,inputs,work,budget,ledger,'javac',['--release','21','-classpath',str(empty),'-d',str(classes),*sources],30,comment_id,evidence_stage)
    def record(phase,result):
        return {'phase':phase,'task':task,'arm':arm,'candidate_sha256':digest,'status':result['status'],'exit_code':result['exit_code'],'stderr':result['stderr']}
    comp=record('compile',compile_result)
    if compile_result['status']!='completed': return summarize(task,arm,digest,comp)
    test_result=_invoke(task,arm,run,inputs,work,budget,ledger,'java',['-cp',str(classes),'VisibleTest'],5,comment_id,evidence_stage)
    return summarize(task,arm,digest,comp,record('test',test_result))


def run_oracle(task,candidate,scratch,budget,ledger,*,comment_id=None,evidence_stage='remote'):
    require_ready()
    candidate,scratch,arm=_scope(task,candidate,scratch,budget,ledger)
    run,inputs,work,empty,classes,sources=_prepare(task,candidate,scratch,True)
    result=_invoke(task,arm,run,inputs,work,budget,ledger,'javac',['--release','21','-classpath',str(empty),'-d',str(classes),*sources],30,comment_id,evidence_stage)
    if result['status'] in ('failed','timeout'): return {'passed':False}
    if result['status']!='completed' or result['exit_code']!=0: raise RuntimeError('oracle compile interrupted')
    nonces={case:secrets.token_hex(24) for case in CASES[task]};records=[]
    for case,nonce in nonces.items():
        result=_invoke(task,arm,run,inputs,work,budget,ledger,'java',['-cp',str(classes),'Launcher',nonce,case],5,comment_id,evidence_stage)
        if result['status'] not in ('completed','failed','timeout'): raise RuntimeError('oracle execution interrupted')
        records.append({'case':case,'exit':'timeout' if result['status']=='timeout' else result['exit_code'],'stdout':result['stdout']})
    return compare(task,nonces,records)
