"""F03 initial-attempt coordinator. No source execution or acceptance here.

Sandbox/review guards currently deny execution. Visible tests, repairs and the
independent final oracle require a future isolated runner and are not implemented.
"""
import hashlib
import json
from pathlib import Path
from baseline.edit_service import apply
from baseline.launch_guard import _read, artifact_preflight
from baseline.model_requests import prepare_request


def prepare_initial(task,arm,source,scratch,budget,ledger,*,lst_classpath):
    item=prepare_request(task,arm,source,scratch,0,budget,ledger,lst_classpath=lst_classpath)
    return {'task':task,'arm':arm,'source':Path(source),'scratch':Path(scratch),
            'request':item,'lst_classpath':lst_classpath}


def submit_initial(plan,budget,ledger,candidates,*,manifest_sha256):
    """Submit only after independent gates pass; stage result without accepting it."""
    from baseline.sandbox.guard import require_ready
    from baseline.review_guard import require_reviewed
    require_ready(); require_reviewed()
    req=plan['request']; task=plan['task']; arm=plan['arm']
    proof=plan['scratch']/(task+'-'+arm+'-0.integrity.json')
    ticket=artifact_preflight(budget,ledger,task=task,arm=arm,manifest_sha256=manifest_sha256,
                              request_sha256=req['request_sha256'],proof_path=proof)
    result=budget.run(ledger,req['command'],task=task,arm=arm,kind='initial',component='model',gpu=True,
                      gpu_receipt=req['receipt_path'],gpu_output=req['output_path'],
                      gpu_request_sha256=req['request_sha256'],gpu_integrity_ticket=ticket)
    if result.get('status')!='completed' or result.get('global_status')!='completed':
        raise RuntimeError('model run failed or accounting uncertain')
    raw=_read(req['output_path'],4*1024**2)
    receipt=json.loads(_read(req['receipt_path'],16384))
    if hashlib.sha256(raw).hexdigest()!=receipt.get('output_sha256'):
        raise RuntimeError('model output changed after receipt verification')
    candidate,hashes=apply(task,arm,plan['source'],candidates,plan['scratch'],raw.decode('utf-8'),
                           req['locators'],budget,ledger,lst_classpath=plan['lst_classpath'])
    return {'status':'candidate_staged','candidate':candidate,'file_sha256':hashes,
            'accepted':False,'oracle_result':None,'model_result':result}
