import base64
import unittest
from baseline.oracles.compare import compare
from baseline.oracles.controller import CASES

class OracleCompareTest(unittest.TestCase):
    def setUp(self):
        self.nonces={case:format(i+1,'048x') for i,case in enumerate(CASES['access'])}
        self.records=[{'case':case,'exit':0,'stdout':(self.nonces[case]+':'+case+':').encode()+base64.b64encode(value.encode())+b'\n'} for case,value in CASES['access'].items()]
    def test_pass_requires_all_independent_cases(self):
        self.assertEqual(compare('access',self.nonces,self.records),{'passed':True})
        self.assertEqual(compare('access',self.nonces,self.records[:-1]),{'passed':False})
        bad=[dict(x) for x in self.records];bad[0]['stdout']=b'PASS\n'
        self.assertEqual(compare('access',self.nonces,bad),{'passed':False})
        bad=[dict(x) for x in self.records];bad[0]['exit']='timeout'
        self.assertEqual(compare('access',self.nonces,bad),{'passed':False})
    def test_invalid_duplicates_and_wrong_nonce_fail(self):
        bad=[dict(x) for x in self.records];bad[0]['stdout']=b'0'*48+b':'+bad[0]['case'].encode()+b':dHJ1ZQ==\n'
        self.assertEqual(compare('access',self.nonces,bad),{'passed':False})
        with self.assertRaises(ValueError): compare('access',self.nonces,[self.records[0],self.records[0]])
        nonces=dict(self.nonces);nonces[next(iter(nonces))]='bad'
        with self.assertRaises(ValueError): compare('access',nonces,self.records)
