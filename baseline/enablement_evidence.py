"""Fail-closed validation of a trusted coordinator's live evidence snapshot.

This is not a credential, does not fetch or authenticate its inputs, and does
not open either production guard. The coordinator must obtain GitHub metadata
and the manager's procedural review evidence from their real sources, then
bind it to the process that runs the checks. Same-UID actors and a compromised
coordinator remain inside the trust boundary.
"""
import re

SHA40=re.compile(r'^[0-9a-f]{40}$')
SHA256=re.compile(r'^[0-9a-f]{64}$')
PR='https://github.com/caglarkc/ai-native-language/pull/36'
BRANCH='feat/F03-T04-baselines'
CHECKS={'java-clean':'Java clean environment','plan-integrity':'Plan integrity','GitGuardian Security Checks':''}
SCOPES=frozenset({'sandbox','runner','protocol','rights'})
# File digests are in addition to the clean exact-commit check, not replacements.
REQUIRED=frozenset({'baseline/context.py','baseline/inputs.py','baseline/model_requests.py','baseline/adapters/model.py','baseline/adapters/model_worker.py',
 'baseline/sandbox/guard.py','baseline/sandbox/profile.py','baseline/sandbox/limits.py',
 'baseline/sandbox/checks.py','baseline/review_guard.py',
 'docs/experiments/F03-T04-preregister.md','docs/experiments/F03-T04-model-manifest.json',
 'docs/evidence/F03-T04-rights.md'} | {
  'baseline/dev/'+task+'/'+name for task,names in {
   'access':('AccessPolicy.java','VisibleTest.java','PROMPT.md'),
   'price':('PriceCalculator.java','Checkout.java','Receipt.java','VisibleTest.java','PROMPT.md'),
   'planner':('DependencyPlanner.java','VisibleTest.java','PROMPT.md'),
   'names':('NameNormalizer.java','NameDisplay.java','VisibleTest.java','PROMPT.md')}.items() for name in names})


def verify_facts(snapshot):
    """Validate collected facts; caller must authenticate sources independently.

    A passing return establishes only cross-field consistency. Procedural review
    is manager-attributed agent work, not a claim of human or cryptographic
    agent identity. Never call this with caller-written JSON as an authority.
    """
    if not isinstance(snapshot,dict) or set(snapshot)!={'local_head','remote_head','base_sha','clean','url','branch','state','files','review','checks','environment'}:
        raise ValueError('invalid evidence fields')
    head=snapshot['local_head'];base=snapshot['base_sha']
    if (not isinstance(head,str) or not SHA40.fullmatch(head) or snapshot['remote_head']!=head
        or not isinstance(base,str) or not SHA40.fullmatch(base) or snapshot['clean'] is not True
        or snapshot['url']!=PR or snapshot['branch']!=BRANCH or snapshot['state']!='OPEN'):
        raise ValueError('repository/head/clean mismatch')
    files=snapshot['files']
    if not isinstance(files,dict) or not REQUIRED.issubset(files): raise ValueError('missing required file hashes')
    if any(not isinstance(k,str) or not isinstance(v,str) or not SHA256.fullmatch(v) for k,v in files.items()): raise ValueError('invalid file hashes')
    review=snapshot['review']
    if (not isinstance(review,dict) or set(review)!={'head','base','manager','agent','scopes','files','sandbox_environment'}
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
    checks=snapshot['checks']
    if not isinstance(checks,dict) or set(checks)!=set(CHECKS): raise ValueError('missing or extra checks')
    for name,workflow in CHECKS.items():
        c=checks[name]
        if (not isinstance(c,dict) or set(c)!={'status','conclusion','head','base','workflow','source'}
            or c['status']!='COMPLETED' or c['conclusion']!='SUCCESS' or c['head']!=head or c['base']!=base
            or c['workflow']!=workflow or c['source']!=('github-actions' if workflow else 'gitguardian')):
            raise ValueError('missing, stale or unsuccessful check')
    return True
