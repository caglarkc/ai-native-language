"""Read-only live PR/CI scope collector; never grants execution authority.

The trusted coordinator must separately bind manager review, content hashes,
local identity and host facts. Checkout logs are not signatures: reviewed
workflow code and the trusted GitHub/coordinator boundary remain necessary.
"""
import json
import re
from baseline.enablement_evidence import PR,BRANCH,SHA40,CHECKS
from baseline.remote_snapshot import _run

REPO='repos/caglarkc/ai-native-language'


def _api(path):
    return json.loads(_run(['gh','api',REPO+'/'+path]))


def _pr():
    p=_api('pulls/36')
    try:
        head=p['head']['sha'];base=p['base']['sha'];merge=p['merge_commit_sha']
        if (p['html_url']!=PR or p['state']!='open' or p['head']['ref']!=BRANCH or p['base']['ref']!='main'
            or any(not isinstance(x,str) or not SHA40.fullmatch(x) for x in (head,base,merge))): raise ValueError('PR identity')
        return head,base,merge
    except (KeyError,TypeError) as e: raise ValueError('PR response incomplete') from e


def _checkout(log,merge):
    if not isinstance(log,str) or len(log)>8*1024*1024: raise ValueError('invalid workflow log')
    ref='refs/remotes/pull/36/merge'
    fetch=re.compile(r'\borigin \+'+re.escape(merge)+r':'+re.escape(ref)+r'(?:\s|$)')
    checkout=re.compile(r'\bgit checkout --progress --force '+re.escape(ref)+r'(?:\s|$)')
    lines=[x for x in log.splitlines() if len(x.split('\t',2))==3 and x.split('\t',2)[1]=='Run actions/checkout@11d5960a326750d5838078e36cf38b85af677262']
    fetched=[i for i,x in enumerate(lines) if fetch.search(x)]
    checked=[i for i,x in enumerate(lines) if checkout.search(x)]
    heads=[i for i,x in enumerate(lines) if re.search(r'\bHEAD is now at '+re.escape(merge[:7])+r'\b',x)]
    if len(fetched)!=1 or len(checked)!=1 or len(heads)!=1 or not fetched[0]<checked[0]<heads[0]:
        raise ValueError('checkout scope unavailable or ambiguous')


def collect():
    head,base,merge=_pr()
    commit=_api('git/commits/'+merge)
    try: parents=[x['sha'] for x in commit['parents']]
    except (KeyError,TypeError) as e: raise ValueError('merge parents unavailable') from e
    if commit.get('sha')!=merge or parents!=[base,head]: raise ValueError('merge parents mismatch')
    response=_api('commits/'+head+'/check-runs?per_page=100')
    if not isinstance(response,dict) or not isinstance(response.get('check_runs'),list) or response.get('total_count')!=len(response['check_runs']):
        raise ValueError('check inventory incomplete')
    checks={}
    for name,workflow in CHECKS.items():
        found=[x for x in response['check_runs'] if isinstance(x,dict) and x.get('name')==name]
        if len(found)!=1: raise ValueError('required check missing or ambiguous')
        c=found[0];source='github-actions' if workflow else 'gitguardian'
        if (type(c.get('id')) is not int or c['id']<=0 or c.get('head_sha')!=head
            or c.get('status')!='completed' or c.get('conclusion')!='success'
            or not isinstance(c.get('app'),dict) or c['app'].get('slug')!=source): raise ValueError('invalid check identity or status')
        item={'status':'COMPLETED','conclusion':'SUCCESS','head':head,'base':base,'workflow':workflow,'source':source,
              'check_id':c['id'],'run_id':None,'job_id':None,'event':None,'tested_sha':head,'scope_evidence':'check-run-head'}
        if workflow:
            job=_api('actions/jobs/'+str(c['id']))
            if (job.get('id')!=c['id'] or job.get('head_sha')!=head or job.get('workflow_name')!=workflow
                or job.get('status')!='completed' or job.get('conclusion')!='success'
                or type(job.get('run_id')) is not int or job['run_id']<=0): raise ValueError('job identity mismatch')
            run=_api('actions/runs/'+str(job['run_id']))
            if (run.get('id')!=job['run_id'] or run.get('head_sha')!=head or run.get('head_branch')!=BRANCH
                or run.get('event')!='pull_request' or run.get('name')!=workflow
                or run.get('status')!='completed' or run.get('conclusion')!='success'):
                raise ValueError('run identity mismatch')
            log=_run(['gh','run','view',str(job['run_id']),'--job',str(job['id']),'--log'])
            _checkout(log,merge)
            item.update(run_id=job['run_id'],job_id=job['id'],event='pull_request',tested_sha=merge,scope_evidence='checkout-log-and-merge-parents')
        checks[name]=item
    if _pr()!=(head,base,merge): raise ValueError('PR changed during collection')
    return {'remote_head':head,'base_sha':base,'base_branch':'main','merge_sha':merge,'merge_parents':parents,'checks':checks}


if __name__=='__main__':
    try: print(json.dumps(collect(),sort_keys=True))
    except Exception as exc: raise SystemExit('CI collection failed: '+type(exc).__name__) from exc
