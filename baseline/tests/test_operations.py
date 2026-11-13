import json
import unittest
from baseline.operations import validate

class OperationsTest(unittest.TestCase):
    def test_only_existing_locator_and_exact_fields(self):
        loc={'file':'Example.java','kind':'method','class':'Example','method':'m','parameters':'int','index':None,'node_sha256':'a'*64}
        op={'kind':'replace_body','file':'Example.java','class':'Example','method':'m','parameters':'int','node_sha256':'a'*64,'snippet':'{ return v; }'}
        self.assertEqual(validate(json.dumps({'operations':[op]}),[loc]),[op])
        for change in ({'file':'../escape.java'},{'node_sha256':'b'*64},{'surplus':'x'},{'kind':'replace_file'}):
            bad=dict(op); bad.update(change)
            with self.assertRaises(ValueError): validate(json.dumps({'operations':[bad]}),[loc])
        with self.assertRaises(ValueError): validate(json.dumps({'operations':[op,op]}),[loc])
        with self.assertRaises(ValueError): validate('{"operations":[],"operations":[]}',[loc])
    def test_method_added_only_to_named_class(self):
        loc={'file':'Example.java','kind':'class','class':'Example','method':None,'parameters':None,'index':None,'node_sha256':'c'*64}
        op={'kind':'add_method','file':'Example.java','class':'Example','method':'newMethod','parameters':None,'node_sha256':'c'*64,'snippet':'void newMethod() {}'}
        self.assertEqual(validate(json.dumps({'operations':[op]}),[loc]),[op])
        op['parameters']='int'
        with self.assertRaises(ValueError): validate(json.dumps({'operations':[op]}),[loc])
