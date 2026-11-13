"""Synthetic consistency tests, never evidence of a real approval."""
import unittest
import hashlib
from baseline.enablement_evidence import CHECKS,PR,BRANCH,REQUIRED,CANARIES,verify_facts


def facts():
    head='a'*40;base='b'*40;merge='f'*40;files={name:'c'*64 for name in REQUIRED}
    environment={'os':'test','architecture':'arm64','jdk_sha256':'d'*64,'profile_sha256':'e'*64}
    cases={name:{'status':'PASS','evidence':'synthetic canary observation','sha256':hashlib.sha256(b'synthetic canary observation').hexdigest()} for name in CANARIES}
    canary={'comment_id':43,'url':PR+'#issuecomment-43','created_at':'test','sha256':'9'*64,'record':{'head':head,'environment':dict(environment),'run_id':'8'*32,'observed_by':'caglarkc','cases':cases}}
    return {'local_head':head,'remote_head':head,'base_sha':base,'base_branch':'main','merge_sha':merge,'merge_parents':[base,head],'clean':True,'url':PR,'branch':BRANCH,'state':'OPEN','files':files,'environment':dict(environment),'canary':canary,
            'review':{'head':head,'base':base,'manager':'caglarkc','agent':'baseline_review','scopes':dict.fromkeys(('sandbox','runner','protocol','rights'),'PASS'),
                      'files':dict(files),'sandbox_environment':environment,'canary':{'comment_id':43,'sha256':'9'*64}},
            'checks':{name:{'status':'COMPLETED','conclusion':'SUCCESS','head':head,'base':base,'workflow':workflow,'source':'github-actions' if workflow else 'gitguardian',
                            'check_id':100+i,'run_id':200+i if workflow else None,'job_id':100+i if workflow else None,
                            'event':'pull_request' if workflow else None,'tested_sha':merge if workflow else head,
                            'scope_evidence':'checkout-log-and-merge-parents' if workflow else 'check-run-head'} for i,(name,workflow) in enumerate(CHECKS.items())}}

class EvidenceTest(unittest.TestCase):
    def test_complete_synthetic_facts_are_consistent_only(self):self.assertTrue(verify_facts(facts()))
    def test_changed_commit_prompt_manifest_review_or_ci_fail(self):
        changes=[('remote_head','f'*40),('base_sha','f'*40),('clean',False),('url','https://example.com')]
        for key,value in changes:
            x=facts();x[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):verify_facts(x)
        for name in ('baseline/context.py','docs/experiments/F03-T04-model-manifest.json'):
            x=facts();x['files'][name]='f'*64
            with self.subTest(file=name),self.assertRaises(ValueError):verify_facts(x)
        x=facts();x['environment']['jdk_sha256']='f'*64
        with self.assertRaises(ValueError):verify_facts(x)
        for scope in ('sandbox','runner','protocol','rights'):
            x=facts();x['review']['scopes'][scope]='PENDING'
            with self.subTest(scope=scope),self.assertRaises(ValueError):verify_facts(x)
        for field,value in (('status','IN_PROGRESS'),('conclusion','FAILURE'),('head','f'*40),('base','f'*40),('source','other')):
            x=facts();x['checks']['java-clean'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):verify_facts(x)
        x=facts();del x['checks']['GitGuardian Security Checks']
        with self.assertRaises(ValueError):verify_facts(x)
    def test_base_branch_and_merge_run_provenance_are_required(self):
        for key,value in (('base_branch','other'),('merge_sha','0'*40),('merge_parents',['a'*40,'b'*40]),('merge_parents',[])):
            x=facts();x[key]=value
            # A different merge hash is rejected by the individual test scope.
            with self.subTest(key=key),self.assertRaises(ValueError):verify_facts(x)
        x=facts();del x['base_branch']
        with self.assertRaises(ValueError):verify_facts(x)
        for field,value in (('run_id',None),('run_id',True),('run_id',0),('job_id',999),('check_id',999),('event','push'),('tested_sha','a'*40),('scope_evidence','claimed')):
            x=facts();x['checks']['java-clean'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):verify_facts(x)
        x=facts();x['checks']['java-clean']['run_id']=x['checks']['plan-integrity']['run_id']
        with self.assertRaises(ValueError):verify_facts(x)
        for field,value in (('tested_sha','f'*40),('scope_evidence','checkout-log-and-merge-parents'),('run_id',1)):
            x=facts();x['checks']['GitGuardian Security Checks'][field]=value
            with self.subTest(thirdparty=field),self.assertRaises(ValueError):verify_facts(x)

class RemoteEvidenceTest(unittest.TestCase):
    def test_remote_requires_own_exact_scope_not_local_model_manifest(self):
        from baseline.enablement_evidence import REMOTE_REQUIRED
        snapshot=facts()
        files={name:'c'*64 for name in REMOTE_REQUIRED}
        snapshot['files']=files; snapshot['review']['files']=dict(files)
        self.assertTrue(verify_facts(snapshot,stage='remote'))
        self.assertNotIn('docs/experiments/F03-T04-model-manifest.json',files)
        name='baseline/remote_worker.py'
        del snapshot['files'][name]; del snapshot['review']['files'][name]
        with self.assertRaises(ValueError):verify_facts(snapshot,stage='remote')

class CanaryEvidenceTest(unittest.TestCase):
    def test_owner_pass_without_canary_is_not_enough(self):
        value=facts();del value['review']['canary']
        with self.assertRaises(ValueError):verify_facts(value)
        value=facts();del value['canary']
        with self.assertRaises(ValueError):verify_facts(value)
    def test_canary_scope_failure_or_evidence_change_fails_closed(self):
        import copy
        changes=[('head','f'*40),('run_id',''),('observed_by','other')]
        for field,value in changes:
            sample=facts();sample['canary']['record'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):verify_facts(sample)
        sample=facts();sample['canary']['record']['environment']['jdk_sha256']='f'*64
        with self.assertRaises(ValueError):verify_facts(sample)
        for name in CANARIES:
            for field,value in (('status','FAIL'),('evidence','changed'),('sha256','f'*64)):
                sample=facts();sample['canary']['record']['cases'][name][field]=value
                with self.subTest(case=name,field=field),self.assertRaises(ValueError):verify_facts(sample)
            sample=facts();del sample['canary']['record']['cases'][name]
            with self.subTest(missing=name),self.assertRaises(ValueError):verify_facts(sample)
        sample=facts();sample['review']['canary']['sha256']='f'*64
        with self.assertRaises(ValueError):verify_facts(sample)
