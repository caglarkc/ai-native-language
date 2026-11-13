"""Synthetic consistency tests, never evidence of a real approval."""
import copy
import unittest
from baseline.enablement_evidence import CHECKS,PR,BRANCH,REQUIRED,verify_facts


def facts():
    head='a'*40;base='b'*40;files={name:'c'*64 for name in REQUIRED}
    environment={'os':'test','architecture':'arm64','jdk_sha256':'d'*64,'profile_sha256':'e'*64}
    return {'local_head':head,'remote_head':head,'base_sha':base,'clean':True,'url':PR,'branch':BRANCH,'state':'OPEN','files':files,'environment':dict(environment),
            'review':{'head':head,'base':base,'manager':'caglarkc','agent':'baseline_review','scopes':dict.fromkeys(('sandbox','runner','protocol','rights'),'PASS'),
                      'files':dict(files),'sandbox_environment':environment},
            'checks':{name:{'status':'COMPLETED','conclusion':'SUCCESS','head':head,'base':base,'workflow':workflow,'source':'github-actions' if workflow else 'gitguardian'} for name,workflow in CHECKS.items()}}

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
