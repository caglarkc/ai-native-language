import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from baseline.model_requests import prepare_request,MODEL_PATH

ROOT=Path(__file__).resolve().parents[2]
class ModelRequestsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): (ROOT/'.agent-local/f03-t04').mkdir(exist_ok=True)

    def test_request_has_fixed_model_settings_and_no_overwrite(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            scratch=Path(d); messages=[{'role':'user','content':'allowed DEV only'}]
            with patch('baseline.model_requests.prepare',return_value=(messages,[])) as prepared:
                item=prepare_request('access','A',scratch,scratch,0,None,None,lst_classpath='unused')
                req=json.loads(item['request_path'].read_text())
                self.assertEqual(req['model_path'],str(MODEL_PATH)); self.assertEqual(req['messages'],messages)
                self.assertEqual((req['seed'],req['max_tokens'],req['max_input_tokens']),(42,1024,4096))
                self.assertEqual(item['command'][1:5],['-I','-S','-B',str(ROOT/'baseline/local_bootstrap.py')])
                self.assertFalse(item['output_path'].exists()); self.assertFalse(item['receipt_path'].exists())
                with self.assertRaisesRegex(ValueError,'already exist'): prepare_request('access','A',scratch,scratch,0,None,None,lst_classpath='unused')
                self.assertEqual(prepared.call_count,1)
    def test_outside_scratch_and_invalid_attempt_fail_before_inspection(self):
        with tempfile.TemporaryDirectory() as d, patch('baseline.model_requests.prepare') as prepared:
            with self.assertRaises(ValueError): prepare_request('access','A',d,Path(d),0,None,None,lst_classpath='unused')
            with self.assertRaises(ValueError): prepare_request('access','A',d,Path(d),4,None,None,lst_classpath='unused')
            prepared.assert_not_called()

    def test_real_budgeted_request_preparation_preserves_equal_context(self):
        import os,subprocess
        from baseline.budget import GlobalBudget
        from baseline.tests.test_budget import manifest
        from metrics.harness import Ledger,initialize_authority
        jdk=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home/bin'
        cp=(ROOT/'.agent-local/f01-t02/cp.txt').read_text().strip()
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d);classes=root/'classes';classes.mkdir();scratch=root/'scratch';scratch.mkdir()
            subprocess.run([str(jdk/'javac'),'-proc:none','-cp',cp,'-d',str(classes),str(ROOT/'baseline/adapters/LstEdit.java'),str(ROOT/'baseline/adapters/LstInspect.java')],check=True,capture_output=True)
            cp=str(classes)+os.pathsep+cp
            auth=root/'authority'; initialize_authority(auth);g=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            a=Ledger(root/'a.sqlite',manifest('access','A'),authority_root=auth);b=Ledger(root/'b.sqlite',manifest('access','B'),authority_root=auth)
            try:
                first=prepare_request('access','A',ROOT/'baseline/dev/access',scratch,0,g,a,lst_classpath=cp)
                second=prepare_request('access','B',ROOT/'baseline/dev/access',scratch,0,g,b,lst_classpath=cp)
                ra=json.loads(first['request_path'].read_text()); rb=json.loads(second['request_path'].read_text())
                self.assertEqual(ra['messages'][1],rb['messages'][1]); self.assertEqual(first['locators'],second['locators'])
                self.assertEqual(a.totals()['tools'],1);self.assertEqual(b.totals()['tools'],1)
                self.assertFalse(first['output_path'].exists());self.assertFalse(second['receipt_path'].exists())
            finally:g.close();a.close();b.close()
