"""Guarded DEV A/B remote task loop; no key or API call is made at import."""
import os
import json
import time
from pathlib import Path
from baseline import remote_submit
from baseline.launch_guard import _read
from baseline.operations import _unique
from baseline.coordinator import assess_candidate
from baseline.edit_service import apply, ROOT
from baseline.feedback import VisibleFeedback, candidate_digest
from baseline.prepare_service import prepare
from baseline.model_integrity import require_task_headroom
from baseline.remote_worker import TASK_ROOT


def run_task(task, arm, scratch, candidates, budget, ledger, key_pipe, *, lst_classpath, comment_id):
    from baseline.guard_context import coordinator
    with coordinator(comment_id):
        from baseline.remote_gpu_policy import require_supported
        require_supported()
        return _run_task(task,arm,scratch,candidates,budget,ledger,key_pipe,lst_classpath=lst_classpath,comment_id=comment_id)


def _run_task(task, arm, scratch, candidates, budget, ledger, key_pipe, *, lst_classpath, comment_id):
    """Initial generation and up to three visible-failure repairs.

    ``key_pipe`` returns a fresh read-only descriptor for each actual call.
    Provider ambiguity blocks the persistent budget and propagates. Invalid
    format is retained as a failed attempt, not silently repaired or excluded.
    """
    from baseline.sandbox.guard import require_ready
    from baseline.review_guard import require_reviewed
    require_ready(); require_reviewed()
    from baseline.remote_gpu_policy import require_supported
    require_supported()
    source=ROOT/'baseline/dev'/task
    scratch=Path(scratch); candidates=Path(candidates)
    events=[]; feedback=None; started=time.monotonic()
    def finish(status, accepted=False, oracle_result=None):
        result={'task':task,'arm':arm,'status':status,'accepted':accepted,'oracle_result':oracle_result,
                'events':events,'wall_seconds':time.monotonic()-started,'gpu_seconds':None,'remote_gpu_seconds':None,
                'baseline_uses_source':True,'pure_p':False,'product_source_fallback':None,'billing_amount':None}
        path=scratch/(task+'-'+arm+'-remote-summary.json')
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as out:
            json.dump(result,out,ensure_ascii=False,sort_keys=True); out.write('\n'); out.flush(); os.fsync(out.fileno())
        return result
    for attempt in range(4):
        require_task_headroom(TASK_ROOT,16*1024**2)
        _,locators=prepare(task,arm,source,scratch,budget,ledger,lst_classpath=lst_classpath)
        if feedback is not None and candidate_digest(task,source)!=feedback.candidate_sha256:
            raise RuntimeError('repair candidate changed')
        fd=key_pipe()
        try:
            sent=remote_submit.submit(task,arm,source,locators,scratch,budget,ledger,fd,comment_id=comment_id,attempt=attempt,feedback=feedback)
        except RuntimeError:
            # Preserve a bounded, non-content diagnostic before propagating;
            # the persistent global reservation remains the stop authority.
            event={'attempt':attempt,'provider_status':'accounting_uncertain','http_status':None,
                   'finish_reason':None,'usage':None,'roundtrip_seconds':None,
                   'gpu_seconds':None,'remote_gpu_seconds':None,'status':'interrupted'}
            receipt_path=scratch/(task+'-'+arm+'-'+str(attempt)+'-remote.result.json')
            try:
                receipt=json.loads(_read(receipt_path,5*1024**2),object_pairs_hook=_unique)
                statuses={'provider_pending','provider_http','provider_transport','invalid_envelope',
                          'model_unfinished','response_too_large','secret_in_response'}
                if receipt.get('status') in statuses:event['provider_status']=receipt['status']
                status=receipt.get('http_status')
                if type(status) is int and 100<=status<=599:event['http_status']=status
                duration=receipt.get('roundtrip_seconds')
                if type(duration) in (int,float) and 0<=duration<1801:event['roundtrip_seconds']=duration
                response=receipt.get('response')
                if isinstance(response,dict):
                    usage=response.get('usage')
                    if isinstance(usage,dict):
                        event['usage']={k:(v if type(v) is int and v>=0 else None) for k,v in
                            ((name,usage.get(name)) for name in ('prompt_tokens','completion_tokens','total_tokens','reasoning_tokens'))}
                    reason=response.get('finish_reason')
                    if reason in ('stop','length','content_filter','tool_calls'):event['finish_reason']=reason
            except (OSError,ValueError,TypeError,KeyError):pass
            events.append(event)
            finish('interrupted')
            raise
        finally:
            os.close(fd)
        receipt=sent['receipt']; response=receipt.get('response')
        event={'attempt':attempt,'provider_status':receipt['status'],
               'finish_reason':response.get('finish_reason') if isinstance(response,dict) else None,
               'usage':response.get('usage') if isinstance(response,dict) else None,
               'roundtrip_seconds':receipt['roundtrip_seconds'], 'gpu_seconds':None,'remote_gpu_seconds':None, 'status':None}
        events.append(event)
        if receipt['status']!='complete':
            event['status']=receipt['status']
            return finish(event['status'])
        try:
            candidate,hashes=apply(task,arm,source,candidates,scratch,response['content'],locators,budget,ledger,lst_classpath=lst_classpath)
        except (ValueError, RuntimeError) as exc:
            # A worker failure can be reported only if both ledgers still have known cost.
            budget.verify()
            if not ledger.totals()['complete']: raise RuntimeError('edit accounting uncertain') from exc
            event['status']='invalid_proposal' if isinstance(exc,ValueError) else 'edit_failure'
            return finish(event['status'])
        plan={'task':task,'arm':arm,'attempt':attempt,'scratch':scratch,'comment_id':comment_id}
        staged={'status':'candidate_staged','task':task,'arm':arm,'attempt':attempt,
                'candidate':candidate,'file_sha256':hashes,'accepted':False,'oracle_result':None}
        checked=assess_candidate(plan,staged,budget,ledger)
        event['status']=checked['status']
        if checked['status'] in ('terminal','repair_limit_exhausted'):
            return finish(checked['status'],checked['accepted'],checked['oracle_result'])
        if checked['status']!='needs_repair' or attempt==3: raise RuntimeError('invalid repair transition')
        observed=checked['feedback']
        # Compiler diagnostics can contain local paths; send only the verified status.
        feedback=VisibleFeedback(observed.task,observed.arm,observed.candidate_sha256,observed.status,'')
        source=candidate
    raise RuntimeError('task loop ended unexpectedly')
