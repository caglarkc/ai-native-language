import hashlib
import json
import unittest
from unittest.mock import patch
from baseline import canary_source as c
from baseline.tests.test_enablement_evidence import facts


def comment():
    return {'id':43,'issue_url':c.ISSUE,'html_url':c.HTML+'43','author_association':'OWNER','user':{'login':'caglarkc'},
            'created_at':'now','updated_at':'now','body':c.MARKER+json.dumps(facts()['canary']['record'])}

class CanarySourceTest(unittest.TestCase):
    def test_owner_source_hashes_exact_body(self):
        value=comment()
        with patch.object(c,'_api',return_value=value):result=c.fetch(43)
        self.assertEqual(result['sha256'],hashlib.sha256(value['body'].encode()).hexdigest())
        self.assertEqual(result['record'],facts()['canary']['record'])
    def test_wrong_or_modified_source_fails(self):
        for key,value in (('id',44),('author_association','MEMBER'),('updated_at','later'),('user',{'login':'other'}),('body','{}')):
            record=comment();record[key]=value
            with self.subTest(key=key),patch.object(c,'_api',return_value=record),self.assertRaises(ValueError):c.fetch(43)
        record=comment();record['body']=c.MARKER+'{"head":1,"head":2}'
        with patch.object(c,'_api',return_value=record),self.assertRaises(ValueError):c.fetch(43)
