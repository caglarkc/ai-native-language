"""Fail-closed validation of a trusted coordinator's live evidence snapshot.

This is not a credential, does not fetch or authenticate its inputs, and does
not open either production guard. The coordinator must obtain GitHub metadata
and the manager's procedural review evidence from their real sources, then
bind it to the process that runs the checks. Same-UID actors and a compromised
coordinator remain inside the trust boundary.
"""
import re
import hashlib

SHA40=re.compile(r'^[0-9a-f]{40}$')
SHA256=re.compile(r'^[0-9a-f]{64}$')
PR='https://github.com/caglarkc/ai-native-language/pull/36'
BRANCH='feat/F03-T04-baselines'
CHECKS={'java-clean':'Java clean environment','plan-integrity':'Plan integrity','GitGuardian Security Checks':''}
SCOPES=frozenset({'sandbox','runner','protocol','rights'})
CANARIES=frozenset({'compile_visible_oracle','timeout_cleanup','output_bound','rss_observation','network_dns_localhost','unix_socket','process_launch','outside_canary','input_write','oracle_write','path_link_escape','receipt_binding'})
# File digests are in addition to the clean exact-commit check, not replacements.
REQUIRED=frozenset({'baseline/runtime_integrity.py','baseline/local_bootstrap.py','docs/experiments/F03-T04-runtime-manifest.json','baseline/local_budget.py','baseline/local_download.py','baseline/model_integrity.py','baseline/guard_context.py','baseline/remote_capability.py','baseline/sandbox/check_worker.py','metrics/harness.py','metrics/watchdog.py','baseline/context.py','baseline/inputs.py','baseline/model_requests.py','baseline/adapters/model.py','baseline/adapters/model_worker.py',
 'baseline/sandbox/guard.py','baseline/sandbox/profile.py','baseline/sandbox/limits.py',
 'baseline/sandbox/checks.py','baseline/review_guard.py',
 'docs/experiments/F03-T04-preregister.md','docs/experiments/F03-T04-model-identity.json','docs/experiments/F03-T04-model-manifest.json',
 'docs/evidence/F03-T04-rights.md','docs/evidence/F03-T04-local-download.json','docs/decisions/F03-T04-local-model-v1.md'} | {
  'baseline/dev/'+task+'/'+name for task,names in {
   'access':('AccessPolicy.java','VisibleTest.java','PROMPT.md'),
   'price':('PriceCalculator.java','Checkout.java','Receipt.java','VisibleTest.java','PROMPT.md'),
   'planner':('DependencyPlanner.java','VisibleTest.java','PROMPT.md'),
   'names':('NameNormalizer.java','NameDisplay.java','VisibleTest.java','PROMPT.md')}.items() for name in names})
# Remote protocol is independent of unimplemented local-weights manifests.
REMOTE_REQUIRED=frozenset((REQUIRED-{
 'baseline/runtime_integrity.py','baseline/local_bootstrap.py','docs/experiments/F03-T04-runtime-manifest.json','baseline/local_budget.py','baseline/local_download.py','baseline/model_integrity.py','baseline/model_requests.py','baseline/adapters/model.py','baseline/adapters/model_worker.py',
 'docs/experiments/F03-T04-model-identity.json','docs/experiments/F03-T04-model-manifest.json',
 'docs/experiments/F03-T04-preregister.md','docs/evidence/F03-T04-local-download.json','docs/decisions/F03-T04-local-model-v1.md'}) | {
 'baseline/remote_protocol.py','baseline/remote_worker.py','baseline/remote_submit.py','baseline/remote_gpu_policy.py',
 'baseline/remote_coordinator.py','baseline/remote_readiness.py','baseline/remote_capability.py','baseline/guard_context.py',
 'baseline/sandbox/check_worker.py','metrics/watchdog.py','baseline/enablement_snapshot.py',
 'baseline/content_snapshot.py','baseline/enablement_evidence.py','baseline/canary_source.py','baseline/budget.py','metrics/harness.py',
 'docs/experiments/F03-T04-remote-preregister.md','docs/decisions/F03-T04-nvidia-gpu-exception-v1.md'})



def verify_facts(snapshot,*,stage='runtime'):
    """Validate collected facts; caller must authenticate sources independently.

    A passing return establishes only cross-field consistency. Procedural review
    is manager-attributed agent work, not a claim of human or cryptographic
    agent identity. Never call this with caller-written JSON as an authority.
    """
    if stage not in ('predownload','runtime','remote'): raise ValueError('invalid evidence stage')
    if not isinstance(snapshot,dict) or set(snapshot)!={'local_head','remote_head','base_sha','base_branch','merge_sha','merge_parents','clean','url','branch','state','files','review','canary','checks','environment'}:
        raise ValueError('invalid evidence fields')
    head=snapshot['local_head'];base=snapshot['base_sha']
    if (not isinstance(head,str) or not SHA40.fullmatch(head) or snapshot['remote_head']!=head
        or not isinstance(base,str) or not SHA40.fullmatch(base) or snapshot['clean'] is not True
        or snapshot['url']!=PR or snapshot['branch']!=BRANCH or snapshot['base_branch']!='main' or snapshot['state']!='OPEN'):
        raise ValueError('repository/head/clean mismatch')
    merge=snapshot['merge_sha']
    if not isinstance(merge,str) or not SHA40.fullmatch(merge) or merge in (head,base) or snapshot['merge_parents']!=[base,head]:
        raise ValueError('invalid synthetic merge relationship')
    files=snapshot['files']
    required=REMOTE_REQUIRED if stage=='remote' else (REQUIRED if stage=='runtime' else REQUIRED-{'docs/experiments/F03-T04-model-manifest.json','docs/evidence/F03-T04-local-download.json'})
    if not isinstance(files,dict) or not required.issubset(files): raise ValueError('missing required file hashes')
    if stage=='predownload' and 'docs/experiments/F03-T04-model-manifest.json' in files: raise ValueError('runtime manifest in predownload scope')
    if any(not isinstance(k,str) or not isinstance(v,str) or not SHA256.fullmatch(v) for k,v in files.items()): raise ValueError('invalid file hashes')
    review=snapshot['review']
    if (not isinstance(review,dict) or set(review)!={'head','base','manager','agent','scopes','files','sandbox_environment','canary'}
        or review['head']!=head or review['base']!=base or review['manager']!='caglarkc'
        or not isinstance(review['agent'],str) or not review['agent'].strip()
        or not isinstance(review['scopes'],dict) or set(review['scopes'])!=SCOPES
        or any(v!='PASS' for v in review['scopes'].values()) or review['files']!=files):
        raise ValueError('review or file scope mismatch')
    environment=review['sandbox_environment']
    if (not isinstance(environment,dict) or set(environment)!={'os','architecture','jdk_sha256','profile_sha256'}
        or any(not isinstance(environment[k],str) or not environment[k] for k in ('os','architecture'))
        or any(not isinstance(environment[k],str) or not SHA256.fullmatch(environment[k]) for k in ('jdk_sha256','profile_sha256'))
        or snapshot['environment']!=environment):
        raise ValueError('invalid reviewed sandbox environment')
    pointer=review['canary'];canary=snapshot['canary']
    if (not isinstance(pointer,dict) or set(pointer)!={'comment_id','sha256'}
        or type(pointer['comment_id']) is not int or pointer['comment_id']<=0
        or not isinstance(pointer['sha256'],str) or not SHA256.fullmatch(pointer['sha256'])
        or not isinstance(canary,dict) or set(canary)!={'comment_id','url','created_at','sha256','record'}
        or canary['comment_id']!=pointer['comment_id'] or canary['sha256']!=pointer['sha256']
        or canary['url']!=PR+'#issuecomment-'+str(pointer['comment_id'])
        or not isinstance(canary['created_at'],str) or not canary['created_at']):
        raise ValueError('canary evidence source mismatch')
    record=canary['record']
    if (not isinstance(record,dict) or set(record)!={'head','environment','run_id','observed_by','cases'}
        or record['head']!=head or record['environment']!=environment
        or not isinstance(record['run_id'],str) or not re.fullmatch(r'[0-9a-f]{32}',record['run_id'])
        or record['observed_by']!='caglarkc' or not isinstance(record['cases'],dict)
        or set(record['cases'])!=CANARIES):raise ValueError('canary run scope mismatch')
    for case in record['cases'].values():
        if (not isinstance(case,dict) or set(case)!={'status','evidence','sha256'} or case['status']!='PASS'
            or not isinstance(case['evidence'],str) or not case['evidence'].strip()
            or len(case['evidence'].encode('utf-8'))>4096 or not isinstance(case['sha256'],str)
            or not SHA256.fullmatch(case['sha256'])
            or hashlib.sha256(case['evidence'].encode('utf-8')).hexdigest()!=case['sha256']):
            raise ValueError('missing, failed or changed canary evidence')
    checks=snapshot['checks']
    if not isinstance(checks,dict) or set(checks)!=set(CHECKS): raise ValueError('missing or extra checks')
    check_ids=set();run_ids=set();job_ids=set()
    for name,workflow in CHECKS.items():
        c=checks[name]
        if (not isinstance(c,dict) or set(c)!={'status','conclusion','head','base','workflow','source','check_id','run_id','job_id','event','tested_sha','scope_evidence'}
            or c['status']!='COMPLETED' or c['conclusion']!='SUCCESS' or c['head']!=head or c['base']!=base
            or c['workflow']!=workflow or c['source']!=('github-actions' if workflow else 'gitguardian')
            or type(c['check_id']) is not int or c['check_id']<=0 or c['check_id'] in check_ids):
            raise ValueError('missing, stale or unsuccessful check')
        check_ids.add(c['check_id'])
        if workflow:
            if (type(c['run_id']) is not int or c['run_id']<=0 or c['run_id'] in run_ids
                or type(c['job_id']) is not int or c['job_id']<=0 or c['job_id'] in job_ids
                or c['job_id']!=c['check_id'] or c['event']!='pull_request'
                or c['tested_sha']!=merge or c['scope_evidence']!='checkout-log-and-merge-parents'):
                raise ValueError('workflow run or merge scope mismatch')
            run_ids.add(c['run_id']);job_ids.add(c['job_id'])
        elif (c['run_id'] is not None or c['job_id'] is not None or c['event'] is not None
              or c['tested_sha']!=head or c['scope_evidence']!='check-run-head'):
            raise ValueError('third-party check scope mismatch')
    return True
