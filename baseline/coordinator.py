"""F03 coordinator; sandbox and independent review guards deny execution.

The guarded visible and oracle runners are provisional and not yet approved.
"""
import hashlib
import json
from pathlib import Path
from baseline.edit_service import apply
from baseline.launch_guard import _read, artifact_preflight
from baseline.model_requests import prepare_request, ROOT
from baseline.feedback import VisibleFeedback,candidate_digest
from baseline.inputs import FILES,model_input


def prepare_initial(task,arm,source,scratch,budget,ledger,*,lst_classpath):
    item=prepare_request(task,arm,source,scratch,0,budget,ledger,lst_classpath=lst_classpath)
    return {'task':task,'arm':arm,'source':Path(source),'scratch':Path(scratch),
            'request':item,'lst_classpath':lst_classpath,'attempt':0}


def prepare_repair(task,arm,candidate,scratch,attempt,feedback,budget,ledger,*,lst_classpath):
    if type(attempt) is not int or not 1<=attempt<=3: raise ValueError('repair limit')
    item=prepare_request(task,arm,candidate,scratch,attempt,budget,ledger,lst_classpath=lst_classpath,visible_feedback=feedback)
    return {'task':task,'arm':arm,'source':Path(candidate),'scratch':Path(scratch),
            'request':item,'lst_classpath':lst_classpath,'attempt':attempt}


def submit_initial(plan,budget,ledger,candidates,*,manifest_sha256):
    if plan.get('attempt',0)!=0: raise ValueError('not an initial attempt')
    return _submit(plan,budget,ledger,candidates,manifest_sha256=manifest_sha256)


def submit_repair(plan,budget,ledger,candidates,*,manifest_sha256):
    if type(plan.get('attempt')) is not int or not 1<=plan['attempt']<=3: raise ValueError('not a repair')
    return _submit(plan,budget,ledger,candidates,manifest_sha256=manifest_sha256)


def _submit(plan,budget,ledger,candidates,*,manifest_sha256):
    """Submit only after independent gates pass; stage result without accepting it."""
    from baseline.sandbox.guard import require_ready
    from baseline.review_guard import require_reviewed
    require_ready(); require_reviewed()
    from baseline.model_integrity import require_local_classpath
    require_local_classpath(plan['lst_classpath'])
    from baseline.local_budget import require_budget
    require_budget(budget)
    req=plan['request']; task=plan['task']; arm=plan['arm']
    attempt=plan.get('attempt',0)
    proof=plan['scratch']/(task+'-'+arm+'-'+str(attempt)+'.integrity.json')
    ticket=artifact_preflight(budget,ledger,task=task,arm=arm,manifest_sha256=manifest_sha256,
                              request_sha256=req['request_sha256'],proof_path=proof)
    if type(plan.get('comment_id')) is not int or plan.get('evidence_stage')!='runtime':raise RuntimeError('local runtime review required')
    from baseline.remote_capability import issue
    permit=issue(plan['comment_id'],role='local_model',task=task,arm=arm,request_sha256=req['request_sha256'],stage='runtime')
    try:
        command=[*req['command'],task,arm,str(permit)]
        result=budget.run(ledger,command,task=task,arm=arm,kind='initial' if attempt==0 else 'repair',component='model',gpu=True,
                          gpu_receipt=req['receipt_path'],gpu_output=req['output_path'],
                          gpu_request_sha256=req['request_sha256'],gpu_integrity_ticket=ticket,permit_fd=permit)
    finally:
        import os
        os.close(permit)
    if result.get('status')!='completed' or result.get('global_status')!='completed':
        raise RuntimeError('model run failed or accounting uncertain')
    raw=_read(req['output_path'],4*1024**2)
    receipt=json.loads(_read(req['receipt_path'],16384))
    if hashlib.sha256(raw).hexdigest()!=receipt.get('output_sha256'):
        raise RuntimeError('model output changed after receipt verification')
    candidate,hashes=apply(task,arm,plan['source'],candidates,plan['scratch'],raw.decode('utf-8'),
                           req['locators'],budget,ledger,lst_classpath=plan['lst_classpath'])
    return {'status':'candidate_staged','task':task,'arm':arm,'attempt':attempt,'candidate':candidate,'file_sha256':hashes,
            'accepted':False,'oracle_result':None,'model_result':result}


def _stage_identity(plan,staged):
    if not isinstance(plan,dict) or not isinstance(staged,dict): raise ValueError('invalid staged candidate')
    task=plan.get('task'); arm=plan.get('arm'); attempt=plan.get('attempt',0)
    if not isinstance(task,str) or task not in FILES or arm not in ('A','B') or type(attempt) is not int or not 0<=attempt<=3: raise ValueError('invalid plan identity')
    if ('oracle_result' not in staged or staged.get('status')!='candidate_staged' or staged.get('accepted') is not False
            or staged.get('oracle_result') is not None or (staged.get('task'),staged.get('arm'),staged.get('attempt'))!=(task,arm,attempt)):
        raise ValueError('staged task, arm or attempt mismatch')
    try: candidate=Path(staged['candidate'])
    except (KeyError,TypeError): raise ValueError('invalid candidate path') from None
    if not candidate.is_absolute() or candidate.is_symlink() or not candidate.resolve().is_relative_to((ROOT/'.agent-local/f03-t04').resolve()): raise ValueError('candidate outside task storage')
    identity=candidate_digest(task,candidate)
    actual={name:item['sha256'] for name,item in model_input(task,candidate).items()}
    expected=staged.get('file_sha256')
    if not isinstance(expected,dict) or expected!=actual: raise ValueError('staged file identity mismatch')
    return candidate,identity


def assess_candidate(plan,staged,budget,ledger):
    """A failed visible check is repair input; independent oracle is terminal only."""
    from baseline.sandbox.guard import require_ready
    from baseline.review_guard import require_reviewed
    from baseline.sandbox.checks import run_visible,run_oracle
    require_ready(); require_reviewed()
    candidate,identity=_stage_identity(plan,staged); task=plan['task'];arm=plan['arm']
    extra={'comment_id':plan['comment_id'],'evidence_stage':plan.get('evidence_stage','remote')} if 'comment_id' in plan else {}
    visible=run_visible(task,candidate,plan['scratch'],budget,ledger,**extra)
    if _stage_identity(plan,staged)!=(candidate,identity): raise RuntimeError('candidate changed during visible test')
    if not isinstance(visible,dict) or set(visible)!={'status','detail'}: raise ValueError('invalid visible result')
    if visible['status'] in ('compile_failure','test_failure','timeout'):
        feedback=VisibleFeedback(task,arm,identity,visible['status'],visible['detail'])
        feedback.render(task,arm)
        return {'status':'repair_limit_exhausted' if plan.get('attempt',0)>=3 else 'needs_repair','candidate':candidate,'feedback':feedback,'accepted':False,'oracle_result':None}
    if visible['status']!='pass' or visible['detail']!='': raise ValueError('invalid visible status')
    # Oracle details stay in its own restricted ledger/artifacts, never model feedback.
    oracle=run_oracle(task,candidate,plan['scratch'],budget,ledger,**extra)
    if _stage_identity(plan,staged)!=(candidate,identity): raise RuntimeError('candidate changed during oracle')
    if not isinstance(oracle,dict) or set(oracle)!={'passed'} or type(oracle['passed']) is not bool: raise ValueError('invalid oracle result')
    return {'status':'terminal','candidate':candidate,'accepted':oracle['passed'],'oracle_result':oracle['passed']}


def run_task(task,arm,source,scratch,budget,ledger,candidates,*,lst_classpath,manifest_sha256,comment_id=None):
    """Run the fixed initial/visible-repair/terminal-oracle sequence.

    Guard failures and uncertain accounting propagate without synthesizing an
    outcome. Only visible feedback can enter a repair request.
    """
    from baseline.sandbox.guard import require_ready
    from baseline.review_guard import require_reviewed
    require_ready();require_reviewed()
    if comment_id is not None:
        from baseline.model_integrity import require_local_classpath
        require_local_classpath(lst_classpath)
    plan=prepare_initial(task,arm,source,scratch,budget,ledger,lst_classpath=lst_classpath)
    for attempt in range(4):
        if comment_id is not None:plan.update(comment_id=comment_id,evidence_stage='runtime')
        staged=(submit_initial if attempt==0 else submit_repair)(plan,budget,ledger,candidates,manifest_sha256=manifest_sha256)
        result=assess_candidate(plan,staged,budget,ledger)
        if result['status'] in ('terminal','repair_limit_exhausted'): return result
        if result['status']!='needs_repair' or attempt>=3: raise RuntimeError('invalid coordinator transition')
        plan=prepare_repair(task,arm,result['candidate'],scratch,attempt+1,result['feedback'],budget,ledger,lst_classpath=lst_classpath)
    raise RuntimeError('coordinator ended without terminal result')


def run_reviewed_local_task(task,arm,source,scratch,budget,ledger,candidates,*,lst_classpath,manifest_sha256,comment_id):
    """Require local runtime evidence and bind all observer permits to it."""
    from baseline.guard_context import coordinator
    from baseline.model_integrity import require_local_classpath
    require_local_classpath(lst_classpath)
    with coordinator(comment_id,stage='runtime'):
        from baseline.local_budget import require_budget
        setup=require_budget(budget)
        result=run_task(task,arm,source,scratch,budget,ledger,candidates,lst_classpath=lst_classpath,manifest_sha256=manifest_sha256,comment_id=comment_id)
        elapsed,_=budget.verify()
        return dict(result,setup_download_wall_seconds=setup,observed_inclusive_wall_seconds=setup+elapsed,
                    setup_wall_complete=False,gpu_kernel_seconds=None,baseline_uses_source=True,pure_p=False,
                    product_source_fallback=None)
