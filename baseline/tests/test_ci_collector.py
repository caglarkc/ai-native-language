"""Synthetic collector failures; no approvals or live writes."""
import copy
import unittest
from unittest.mock import patch
from baseline import ci_collector as c

HEAD='a'*40;BASE='b'*40;MERGE='c'*40
STEP='Run actions/checkout@11d5960a326750d5838078e36cf38b85af677262'
def line(text):return 'job\t'+STEP+'\t'+text
def log():return '\n'.join((line('git fetch origin +'+MERGE+':refs/remotes/pull/36/merge'),line('git checkout --progress --force refs/remotes/pull/36/merge'),line('HEAD is now at '+MERGE[:7]+' Merge')))
def pr():return {'html_url':c.PR,'state':'open','head':{'sha':HEAD,'ref':c.BRANCH},'base':{'sha':BASE,'ref':'main'},'merge_commit_sha':MERGE}
def data():
    checks=[];out={'pulls/36':pr(),'git/commits/'+MERGE:{'sha':MERGE,'parents':[{'sha':BASE},{'sha':HEAD}]}}
    for i,(name,wf) in enumerate(c.CHECKS.items()):
        cid=100+i;checks.append({'id':cid,'name':name,'head_sha':HEAD,'status':'completed','conclusion':'success','app':{'slug':'github-actions' if wf else 'gitguardian'}})
        if wf:
            rid=200+i;out['actions/jobs/'+str(cid)]={'id':cid,'head_sha':HEAD,'workflow_name':wf,'status':'completed','conclusion':'success','run_id':rid}
            out['actions/runs/'+str(rid)]={'id':rid,'head_sha':HEAD,'head_branch':c.BRANCH,'name':wf,'event':'pull_request','status':'completed','conclusion':'success'}
    out['commits/'+HEAD+'/check-runs?per_page=100']={'total_count':3,'check_runs':checks}
    return out

class CollectorTest(unittest.TestCase):
    def run_collector(self,fixture,logs=None):
        def api(path):return copy.deepcopy(fixture[path])
        with patch.object(c,'_api',side_effect=api),patch.object(c,'_run',return_value=log() if logs is None else logs):return c.collect()
    def test_scopes_and_run_ids_from_authenticated_source_fixture(self):
        result=self.run_collector(data())
        self.assertEqual(result['merge_parents'],[BASE,HEAD]);self.assertEqual(result['checks']['plan-integrity']['tested_sha'],MERGE)
        self.assertEqual(result['checks']['GitGuardian Security Checks']['tested_sha'],HEAD)
    def test_wrong_base_parents_checks_job_run_and_log_fail_closed(self):
        for mutation in ('base','parents','missing','pending','wrongapp','wronghead','job','event','runhead','log'):
            f=data();logs=log()
            if mutation=='base':f['pulls/36']['base']['ref']='develop'
            if mutation=='parents':f['git/commits/'+MERGE]['parents'].reverse()
            if mutation=='missing':f['commits/'+HEAD+'/check-runs?per_page=100']['check_runs'].pop()
            if mutation=='pending':f['commits/'+HEAD+'/check-runs?per_page=100']['check_runs'][0]['status']='in_progress'
            if mutation=='wrongapp':f['commits/'+HEAD+'/check-runs?per_page=100']['check_runs'][0]['app']['slug']='other'
            if mutation=='wronghead':f['commits/'+HEAD+'/check-runs?per_page=100']['check_runs'][0]['head_sha']='d'*40
            if mutation=='job':f['actions/jobs/100']['head_sha']='d'*40
            if mutation=='event':f['actions/runs/200']['event']='push'
            if mutation=='runhead':f['actions/runs/200']['head_sha']='d'*40
            if mutation=='log':logs=logs.replace(MERGE,'d'*40)
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):self.run_collector(f,logs)
    def test_spoofed_wrong_step_and_duplicate_checkout_rejected(self):
        with self.assertRaises(ValueError):self.run_collector(data(),log().replace(STEP,'untrusted step'))
        with self.assertRaises(ValueError):self.run_collector(data(),log()+'\n'+log())
    def test_changed_pr_during_collection_rejected(self):
        f=data();count=0
        def api(path):
            nonlocal count
            result=copy.deepcopy(f[path])
            if path=='pulls/36':
                count+=1
                if count==2:result['base']['sha']='d'*40
            return result
        with patch.object(c,'_api',side_effect=api),patch.object(c,'_run',return_value=log()):
            with self.assertRaisesRegex(ValueError,'changed during'):c.collect()
