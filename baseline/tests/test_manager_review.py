"""Synthetic manager account responses; no real approval is generated."""
import json
import unittest
from unittest.mock import patch
from baseline import manager_review as m
from baseline.tests.test_enablement_evidence import facts


def comment():
    return {'id':42,'issue_url':m.ISSUE,'html_url':m.HTML+'42','author_association':'OWNER','user':{'login':'caglarkc'},
            'created_at':'2026-11-13T00:00:00Z','updated_at':'2026-11-13T00:00:00Z','body':m.MARKER+json.dumps(facts()['review'])}

class ReviewSourceTest(unittest.TestCase):
    def test_owner_comment_is_evidence_only(self):
        with patch.object(m,'_api',return_value=comment()):r=m.fetch(42)
        self.assertEqual(r['review']['agent'],'baseline_review');self.assertNotIn('authorized',r)
    def test_wrong_or_mutated_source_rejected(self):
        for key,value in (('id',43),('issue_url','other'),('html_url','other'),('author_association','MEMBER'),('user',{'login':'other'}),('updated_at','later'),('body','{}')):
            record=comment();record[key]=value
            with self.subTest(key=key),patch.object(m,'_api',return_value=record),self.assertRaises(ValueError):m.fetch(42)
        record=comment();body=facts()['review'];body['manager']='other';record['body']=m.MARKER+json.dumps(body)
        with patch.object(m,'_api',return_value=record),self.assertRaises(ValueError):m.fetch(42)
        for invalid in (0,True,'42'):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):m.fetch(invalid)
    def test_duplicate_head_and_nested_scope_and_file_keys_rejected(self):
        review=facts()['review'];raw=json.dumps(review)
        for key in ('head','sandbox',next(iter(review['files']))):
            token=json.dumps(key)+':'
            altered=raw.replace(token,token+'"conflicting", '+token,1)
            self.assertNotEqual(altered,raw)
            record=comment();record['body']=m.MARKER+altered
            with self.subTest(key=key),patch.object(m,'_api',return_value=record):
                with self.assertRaisesRegex(ValueError,'invalid review body'):m.fetch(42)
