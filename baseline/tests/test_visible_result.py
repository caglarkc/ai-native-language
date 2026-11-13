import unittest
from baseline.visible_result import summarize

class VisibleResultTest(unittest.TestCase):
    def setUp(self):
        self.scope=('access','A','a'*64)
        self.compile={'phase':'compile','task':'access','arm':'A','candidate_sha256':'a'*64,'status':'completed','exit_code':0,'stderr':b''}
        self.test={**self.compile,'phase':'test'}
    def test_pass_failure_and_timeout_are_bounded(self):
        self.assertEqual(summarize(*self.scope,self.compile,self.test),{'status':'pass','detail':''})
        bad={**self.test,'status':'failed','exit_code':1,'stderr':b'x'*5000}
        result=summarize(*self.scope,self.compile,bad)
        self.assertEqual(result['status'],'test_failure');self.assertLessEqual(len(result['detail'].encode()),4096)
        timed={**self.compile,'status':'timeout','exit_code':None}
        self.assertEqual(summarize(*self.scope,timed)['status'],'timeout')
        self.assertEqual(summarize(*self.scope,{**timed,'exit_code':-9})['status'],'timeout')
    def test_wrong_identity_and_unknown_cost_do_not_enable_repair(self):
        for bad in ({**self.test,'task':'names'},{**self.test,'candidate_sha256':'b'*64},{**self.test,'status':'interrupted','exit_code':None},{**self.test,'status':'completed','exit_code':1},{**self.test,'oracle':'hidden'}):
            with self.subTest(bad=bad),self.assertRaises(ValueError): summarize(*self.scope,self.compile,bad)
        with self.assertRaises(ValueError): summarize(*self.scope,self.compile)
