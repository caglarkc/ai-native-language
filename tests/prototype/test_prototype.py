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
JDK=Path(os.environ['JAVA_HOME'])/'bin' if os.environ.get('JAVA_HOME') else ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home/bin'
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
            def read(self,n):return json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(edit)}}]}).encode()
        class Opener:
            def open(self,req,timeout):
                self.request=req;self.timeout=timeout;return Response()
        opener=Opener()
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'sample-secret','PROTOTYPE_API_URL':'https://example.invalid/v1/chat/completions','PROTOTYPE_MODEL':'example'},clear=True),patch('urllib.request.build_opener',return_value=opener):
            result=provider.propose(initial,'topla',max_completion_tokens=500)
        self.assertEqual(core.proposed(initial,result),GRAPH);self.assertNotIn(b'sample-secret',opener.request.data)
        self.assertEqual(opener.request.get_header('Authorization'),'Bearer sample-secret')
        payload=json.loads(opener.request.data);self.assertEqual(payload['max_completion_tokens'],500);self.assertEqual(payload['n'],1);self.assertFalse(payload['stream'])
        self.assertNotIn('temperature',payload)
        self.assertLessEqual(len(opener.request.data),6000)
    def test_api_limits_reject_before_network(self):
        initial={'version':1,'class':'Program','functions':[]}
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'secret','PROTOTYPE_API_URL':'https://example.invalid','PROTOTYPE_MODEL':'model'},clear=True),patch('urllib.request.build_opener') as opener:
            for limit in (0,513,True,-1):
                with self.subTest(limit=limit),self.assertRaises(core.Invalid):provider.propose(initial,'istek',max_completion_tokens=limit)
            with self.assertRaisesRegex(core.Invalid,'6000'):provider.propose(initial,'ş'*3000)
            opener.assert_not_called()
    def test_nvidia_pinned_endpoint_and_completion_parameter(self):
        initial={'version':1,'class':'Program','functions':[]};edit={'base_revision':core.revision(initial),'kind':'replaceProgram','program':GRAPH}
        class Response:
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self,n):return json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(edit)}}]}).encode()
        class Opener:
            def open(self,req,timeout):self.request=req;self.timeout=timeout;return Response()
        opener=Opener()
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'sample-secret','PROTOTYPE_API_URL':'https://other.invalid','PROTOTYPE_MODEL':'other'},clear=True),patch('urllib.request.build_opener',return_value=opener):
            result=provider.propose(initial,'topla',max_completion_tokens=500,provider='nvidia')
        self.assertEqual(core.proposed(initial,result),GRAPH);self.assertEqual(opener.request.full_url,provider.NVIDIA_URL)
        payload=json.loads(opener.request.data);self.assertEqual(payload['model'],provider.NVIDIA_MODEL)
        self.assertEqual(payload['max_tokens'],500);self.assertEqual(payload['reasoning_effort'],'none')
        self.assertNotIn('max_completion_tokens',payload);self.assertFalse(payload['stream']);self.assertNotIn(b'sample-secret',opener.request.data)
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'sample-secret'},clear=True),patch('urllib.request.build_opener',return_value=opener):
            provider.propose(initial,'topla',max_completion_tokens=2048,provider='nvidia')
        self.assertEqual(json.loads(opener.request.data)['max_tokens'],2048);self.assertEqual(opener.timeout,180)
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'sample-secret'},clear=True),patch('urllib.request.build_opener') as never:
            with self.assertRaises(core.Invalid):provider.propose(initial,'topla',max_completion_tokens=2049,provider='nvidia')
            never.assert_not_called()
    def test_nvidia_http_credit_error_is_sanitized_and_not_retried(self):
        import urllib.error
        initial={'version':1,'class':'Program','functions':[]}
        error=urllib.error.HTTPError(provider.NVIDIA_URL,402,'secret body',{},None)
        try:
            with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'sample-secret'},clear=True),patch('urllib.request.build_opener') as opener:
                opener.return_value.open.side_effect=error
                with self.assertRaises(core.Invalid) as caught:provider.propose(initial,'istek',provider='nvidia',max_completion_tokens=500)
                self.assertEqual(caught.exception.category,'provider_http');self.assertIn('402',str(caught.exception));self.assertNotIn('secret',str(caught.exception));self.assertEqual(opener.return_value.open.call_count,1)
        finally:error.close()
    def test_api_incomplete_or_ambiguous_response_is_rejected(self):
        initial={'version':1,'class':'Program','functions':[]}
        class Response:
            def __init__(self,envelope):self.envelope=envelope
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self,n):return json.dumps(self.envelope).encode()
        for choices in ([],[{'finish_reason':'length','message':{'content':'{}'}}],[{'message':{'content':'{}'}}],
                        [{'finish_reason':'stop','message':{'content':'{}'}},{'finish_reason':'stop','message':{'content':'{}'}}]):
            with self.subTest(choices=choices),patch.dict(os.environ,{'PROTOTYPE_API_KEY':'secret','PROTOTYPE_API_URL':'https://example.invalid','PROTOTYPE_MODEL':'model'},clear=True),patch('urllib.request.build_opener') as opener:
                opener.return_value.open.return_value=Response({'choices':choices})
                with self.assertRaises(core.Invalid):provider.propose(initial,'istek')
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'secret'},clear=True),patch('urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=Response({'choices':[{'finish_reason':'length','message':{'content':'{}'}}]})
            with self.assertRaises(provider.ModelFailure) as caught:provider.propose(initial,'istek',provider='nvidia',max_completion_tokens=2048)
            self.assertEqual(caught.exception.category,'model_truncated')
            self.assertEqual(opener.return_value.open.call_count,1)
    def test_provider_envelope_and_model_json_diagnostics_are_distinct_and_safe(self):
        initial={'version':1,'class':'Program','functions':[]}
        class Response:
            def __init__(self,data):self.data=data
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def read(self,n):return self.data
        envelope=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':'{sensitive-fake'}}]}).encode()
        for data,expected in ((b'{sensitive-fake','provider_envelope'),(envelope,'model_json')):
            with self.subTest(expected=expected),patch.dict(os.environ,{'PROTOTYPE_API_KEY':'sensitive-fake'},clear=True),patch('urllib.request.build_opener') as opener:
                opener.return_value.open.return_value=Response(data)
                with self.assertRaises(provider.ModelFailure) as caught:provider.propose(initial,'istek',provider='nvidia')
                self.assertEqual(caught.exception.category,expected);self.assertNotIn('sensitive-fake',str(caught.exception))
    def test_model_invalid_program_diagnostic_is_safe(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);program=root/'p.bin';out=root/'proposal.json'
            with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(['init',str(program)]),0)
                with patch('prototype.provider.propose',return_value={'secret':'sensitive-fake'}):
                    self.assertEqual(main(['propose',str(program),'--request','istek','--output',str(out),'--api']),1)
            self.assertIn('[invalid_program]',err.getvalue());self.assertNotIn('sensitive-fake',err.getvalue());self.assertFalse(out.exists())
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
    def test_empty_fixture_never_calls_provider(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);program=root/'p.bin';output=root/'proposal.json'
            with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(['init',str(program)]),0);before=program.read_bytes()
                with patch('prototype.provider.propose') as provider_call:
                    self.assertEqual(main(['propose',str(program),'--request','topla','--output',str(output),'--fixture','']),1)
                    provider_call.assert_not_called()
                self.assertEqual(program.read_bytes(),before);self.assertFalse(output.exists())
    def test_turkish_identifiers_compile_and_execute(self):
        if not (JDK/'javac').is_file():self.skipTest('JDK21 not present')
        graph={'version':1,'class':'Örnek','functions':[{'name':'toplamı','params':[{'name':'sayı','type':'i32'}],
               'body':[{'kind':'let','name':'değer','value':{'kind':'var','name':'sayı'}},
                       {'kind':'return','value':{'kind':'var','name':'değer'}}]}]}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);program=root/'p.bin';fixture=root/'graph.json';proposal=root/'proposal.json';java=root/'Örnek.java'
            fixture.write_text(json.dumps(graph,ensure_ascii=False),encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['init',str(program),'--class-name','Örnek']),0)
                self.assertEqual(main(['propose',str(program),'--request','sayıyı döndür','--fixture',str(fixture),'--output',str(proposal)]),0)
                self.assertEqual(main(['apply',str(program),str(proposal)]),0)
                self.assertEqual(main(['emit',str(program),'--output',str(java)]),0)
            (root/'Smoke.java').write_text('class Smoke { public static void main(String[] x) { if (Örnek.toplamı(23)!=23) throw new AssertionError(); } }',encoding='utf-8')
            subprocess.run([str(JDK/'javac'),'-encoding','UTF-8','-proc:none','--release','21','-d',str(root),str(java),str(root/'Smoke.java')],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(root),'Smoke'],check=True,capture_output=True,timeout=10)
