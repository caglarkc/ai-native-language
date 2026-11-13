"""Synthetic GitHub responses, no remote writes or model activity."""
import json
import subprocess
import unittest
from unittest.mock import patch
from baseline import remote_snapshot as s

class RemoteSnapshotTest(unittest.TestCase):
    def test_exact_head_and_clean_observation_does_not_authorize(self):
        head='a'*40
        responses=[s.ORIGIN,head,s.BRANCH,'',json.dumps({'url':s.PR,'state':'OPEN','headRefName':s.BRANCH,'headRefOid':head,'baseRefName':'main'})]
        with patch.object(s,'_run',side_effect=responses): result=s.observe()
        self.assertTrue(result['heads_match']);self.assertTrue(result['clean_tracked_and_untracked'])
        self.assertFalse(result['remote_review_verified']);self.assertFalse(result['sandbox_review_verified']);self.assertFalse(result['inference_authorized'])
    def test_mismatch_dirty_and_invalid_pr_are_not_ready(self):
        def sequence(pr,dirty=''):
            return [s.ORIGIN,'a'*40,s.BRANCH,dirty,json.dumps(pr)]
        pr={'url':s.PR,'state':'OPEN','headRefName':s.BRANCH,'headRefOid':'b'*40,'baseRefName':'main'}
        with patch.object(s,'_run',side_effect=sequence(pr,'?? x')): result=s.observe()
        self.assertFalse(result['heads_match']);self.assertFalse(result['clean_tracked_and_untracked']);self.assertFalse(result['inference_authorized'])
        for field,value in (('url','https://example.com'),('state','CLOSED'),('headRefOid','a'*39),('baseRefName','other')):
            bad=dict(pr);bad[field]=value
            with self.subTest(field=field),patch.object(s,'_run',side_effect=sequence(bad)),self.assertRaisesRegex(RuntimeError,'identity'):
                s.observe()
    def test_no_cached_fallback_on_cli_error(self):
        with patch.object(s,'_run',side_effect=subprocess.TimeoutExpired('gh',20)):
            with self.assertRaises(subprocess.TimeoutExpired):s.observe()
