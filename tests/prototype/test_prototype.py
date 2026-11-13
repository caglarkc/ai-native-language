import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from prototype import core,provider
from prototype.cli import main

ROOT=Path(__file__).resolve().parents[2]
GRAPH=json.loads((ROOT/'prototype/example-graph.json').read_text())
JDK=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home/bin'
class PrototypeTest(unittest.TestCase):
    def test_binary_roundtrip_corruption_and_strict_graph(self):
        data=core.encode(GRAPH);self.assertEqual(core.decode(data),GRAPH)
        with self.assertRaises(core.Invalid):core.decode(data[:-1]+b'x')
        with self.assertRaises(core.Invalid):core.parse('{"a":1,"a":2}')
        for node in ({'kind':'raw','source':'return 1;'}, {'kind':'var','name':'missing'}, {'kind':'int','value':True}):
            p=json.loads(json.dumps(GRAPH));p['functions'][0]['body'][-1]['value']=node
            with self.subTest(node=node),self.assertRaises(core.Invalid):core.encode(p)
    def test_fixture_review_apply_and_compile(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);program=root/'p.bin';proposal=root/'proposal.json';java=root/'Program.java';fixture=ROOT/'prototype/example-graph.json'
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(['init',str(program)]),0)
                self.assertEqual(main(['propose',str(program),'--request','İki sayıyı topla','--output',str(proposal),'--fixture',str(fixture)]),0)
                self.assertIn('model çağrısı yapılmadı',output.getvalue());self.assertIn('+    public static int topla',output.getvalue())
                self.assertEqual(core.read_program(program)['functions'],[])
                self.assertEqual(main(['apply',str(program),str(proposal)]),0)
                with contextlib.redirect_stderr(io.StringIO()):self.assertEqual(main(['apply',str(program),str(proposal)]),1)
                self.assertEqual(main(['emit',str(program),'--output',str(java)]),0)
            self.assertEqual(core.read_program(program),GRAPH)
            if not (JDK/'javac').is_file():self.skipTest('JDK21 not present')
            (root/'Smoke.java').write_text('class Smoke { public static void main(String[] x) { if (Program.topla(2,3)!=5) throw new AssertionError(); } }')
            subprocess.run([str(JDK/'javac'),'-proc:none','--release','21','-d',str(root),str(java),str(root/'Smoke.java')],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(root),'Smoke'],check=True,capture_output=True,timeout=10)
    def test_opt_in_api_real_protocol_mock_and_key_not_in_payload(self):
        initial={'version':1,'class':'Program','functions':[]};edit={'base_revision':core.revision(initial),'kind':'replaceProgram','program':GRAPH}
        class Response:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self,n):return json.dumps({'choices':[{'message':{'content':json.dumps(edit)}}]}).encode()
        class Opener:
            def open(self,req,timeout):
                self.request=req;self.timeout=timeout;return Response()
        opener=Opener()
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'sample-secret','PROTOTYPE_API_URL':'https://example.invalid/v1/chat/completions','PROTOTYPE_MODEL':'example'},clear=True),patch('urllib.request.build_opener',return_value=opener):
            result=provider.propose(initial,'topla')
        self.assertEqual(core.proposed(initial,result),GRAPH);self.assertNotIn(b'sample-secret',opener.request.data)
        self.assertEqual(opener.request.get_header('Authorization'),'Bearer sample-secret')
    def test_rejects_bad_api_url_without_call(self):
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'secret','PROTOTYPE_API_URL':'http://example.invalid','PROTOTYPE_MODEL':'model'},clear=True),patch('urllib.request.build_opener') as opener:
            with self.assertRaises(core.Invalid):provider.propose({'version':1,'class':'Program','functions':[]},'istek')
            opener.assert_not_called()
    def test_invalid_model_output_never_changes_program(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);program=root/'p.bin';output=root/'proposal.json'
            with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(['init',str(program)]),0);before=program.read_bytes()
                bad={'base_revision':core.revision(core.read_program(program)),'kind':'replaceProgram','program':{'version':1,'class':'Program','functions':[{'name':'x','params':[],'body':[{'kind':'return','value':{'kind':'raw','source':'danger'}}]}]}}
                with patch('prototype.provider.propose',return_value=bad):
                    self.assertEqual(main(['propose',str(program),'--request','istek','--output',str(output),'--api']),1)
                self.assertEqual(program.read_bytes(),before);self.assertFalse(output.exists())
