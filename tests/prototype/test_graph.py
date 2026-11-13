"""Experimental PXP2 graph tests; synthetic fixtures only."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from prototype import core,interpreter,provider
from prototype.cli import main

ROOT=Path(__file__).resolve().parents[2]
P=json.loads((ROOT/'prototype/example-cfg.json').read_text())
JDK=Path(os.environ['JAVA_HOME'])/'bin' if os.environ.get('JAVA_HOME') else ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home/bin'

def idnum(n):return format(n,'032x')

def two_arg_program(op,returns='i32',base=101,name='işlem'):
    return {'version':2,'program_id':idnum(base),'class':'Program','functions':[{'id':idnum(base+1),'name':name,'params':[{'name':'x','type':'i32'},{'name':'y','type':'i32'}],'returns':returns,'entry':idnum(base+2),'blocks':[{'id':idnum(base+2),'params':[{'id':idnum(base+3),'type':'i32'},{'id':idnum(base+4),'type':'i32'}],'ops':[{'id':idnum(base+5),'opcode':op,'type':returns,'inputs':[idnum(base+3),idnum(base+4)]}],'term':{'id':idnum(base+6),'kind':'return','value':idnum(base+5)}}]}]}

def swap_function():
    i=idnum
    return {'id':i(501),'name':'değiştir','params':[{'name':'x','type':'i32'},{'name':'y','type':'i32'}],'returns':'i32','entry':i(502),'blocks':[
        {'id':i(502),'params':[{'id':i(503),'type':'i32'},{'id':i(504),'type':'i32'}],'ops':[{'id':i(505),'opcode':'const','type':'i32','value':0}],
         'term':{'id':i(506),'kind':'branch','target':i(507),'args':[i(503),i(504),i(505)]}},
        {'id':i(507),'params':[{'id':i(508),'type':'i32'},{'id':i(509),'type':'i32'},{'id':i(510),'type':'i32'}],
         'ops':[{'id':i(511),'opcode':'const','type':'i32','value':1},{'id':i(512),'opcode':'lt','type':'bool','inputs':[i(510),i(511)]}],
         'term':{'id':i(513),'kind':'cond_branch','condition':i(512),'if_true':{'target':i(507),'args':[i(509),i(508),i(511)]},'if_false':{'target':i(514),'args':[i(508)]}}},
        {'id':i(514),'params':[{'id':i(515),'type':'i32'}],'ops':[],'term':{'id':i(516),'kind':'return','value':i(515)}}]}

class GraphTest(unittest.TestCase):
    def test_pxp2_preview_apply_binary_and_java_algorithm(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);program=root/'p.bin';proposal=root/'edit.json';java=root/'Program.java'
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(['init',str(program),'--format','pxp2','--program-id',P['program_id']]),0)
                before=program.read_bytes();self.assertEqual(before[:4],b'PXP2')
                self.assertEqual(main(['propose',str(program),'--request','1 ile n arasını topla','--fixture',str(ROOT/'prototype/example-cfg.json'),'--output',str(proposal)]),0)
                self.assertEqual(program.read_bytes(),before);self.assertIn('switch (_pc)',output.getvalue())
                self.assertEqual(main(['apply',str(program),str(proposal)]),0)
                self.assertEqual(main(['emit',str(program),'--output',str(java)]),0)
                with contextlib.redirect_stderr(io.StringIO()):self.assertEqual(main(['apply',str(program),str(proposal)]),1)
            self.assertEqual(core.read_program(program),P);self.assertEqual(core.decode(core.encode(P)),P)
            if not (JDK/'javac').is_file():self.skipTest('JDK21 not present')
            (root/'Smoke.java').write_text('class Smoke { public static void main(String[] a) { if (Program.toplam(-3)!=0 || Program.toplam(0)!=0 || Program.toplam(1)!=1 || Program.toplam(10)!=55 || Program.toplam(100)!=5050 || Program.toplam(65536)!=-2147450880 || Program.artır(2147483647)!=-2147483648) throw new AssertionError(); } }',encoding='utf-8')
            subprocess.run([str(JDK/'javac'),'-encoding','UTF-8','-proc:none','--release','21','-d',str(root),str(java),str(root/'Smoke.java')],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(root),'Smoke'],check=True,capture_output=True,timeout=15)
        for n,expected in ((-3,0),(0,0),(1,1),(10,55),(100,5050),(65536,-2147450880)):
            self.assertEqual(interpreter.run(P,P['functions'][1]['id'],[n]),expected)
        self.assertEqual(interpreter.run(P,P['functions'][0]['id'],[2147483647]),-2147483648)
    def test_i32_division_remainder_and_comparison(self):
        for op,args,expected in (('div',[-7,3],-2),('rem',[-7,3],-1),('div',[-2147483648,-1],-2147483648),('lt',[-1,0],True),('eq',[5,5],True)):
            p=two_arg_program(op,'bool' if op in ('lt','eq') else 'i32');self.assertEqual(interpreter.run(p,idnum(102),args),expected)
        with self.assertRaises(ArithmeticError):interpreter.run(two_arg_program('rem'),idnum(102),[1,0])
    def test_java_division_remainder_bool_and_exception(self):
        if not (JDK/'javac').is_file():self.skipTest('JDK21 not present')
        p=two_arg_program('div',base=101,name='böl');p['functions']+=two_arg_program('rem',base=201,name='kalan')['functions']
        p['functions']+=two_arg_program('lt','bool',base=301,name='küçük')['functions'];p['functions'].append(swap_function())
        self.assertEqual(interpreter.run(p,idnum(501),[2,7]),7)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'Program.java').write_text(core.emit(p),encoding='utf-8')
            (root/'Smoke.java').write_text('class Smoke { public static void main(String[] a) { if (Program.böl(-7,3)!=-2 || Program.kalan(-7,3)!=-1 || Program.böl(-2147483648,-1)!=-2147483648 || !Program.küçük(-1,0) || Program.küçük(1,0) || Program.değiştir(2,7)!=7) throw new AssertionError(); try { Program.böl(1,0); throw new AssertionError(); } catch (ArithmeticException ok) {} } }',encoding='utf-8')
            subprocess.run([str(JDK/'javac'),'-encoding','UTF-8','-proc:none','--release','21','-d',str(root),str(root/'Program.java'),str(root/'Smoke.java')],check=True,capture_output=True,timeout=30)
            subprocess.run([str(JDK/'java'),'-cp',str(root),'Smoke'],check=True,capture_output=True,timeout=10)
    def test_invalid_cfg_bindings_types_ids_and_step_limit(self):
        cases=[]
        p=copy.deepcopy(P);p['functions'][1]['blocks'][1]['term']['condition']=p['functions'][1]['blocks'][1]['params'][0]['id'];cases.append(p)
        p=copy.deepcopy(P);p['functions'][1]['blocks'][3]['term']['target']=idnum(999);cases.append(p)
        p=copy.deepcopy(P);p['functions'][1]['blocks'][2]['ops'][0]['inputs'][0]=p['functions'][1]['blocks'][0]['params'][0]['id'];cases.append(p)
        p=copy.deepcopy(P);p['functions'][1]['blocks'][0]['term']['args'].pop();cases.append(p)
        p=copy.deepcopy(P);p['functions'][1]['blocks'][3]['ops'][0]['callee']=idnum(999);cases.append(p)
        p=copy.deepcopy(P);p['functions'][1]['blocks'][1]['id']=p['functions'][0]['id'];cases.append(p)
        p=copy.deepcopy(P);p['functions'][1]['blocks'][1]['ops'][0]['type']='i32';cases.append(p)
        p=copy.deepcopy(P);p['functions'][1]['blocks'][0]['ops'][0]['value']=True;cases.append(p)
        p=copy.deepcopy(P);p['functions'][1]['blocks'][0]['ops'][0]={'id':idnum(11),'opcode':'raw','type':'i32','source':'return 1;'};cases.append(p)
        p=copy.deepcopy(P);p['functions'][1]['blocks'].append({'id':idnum(800),'params':[{'id':idnum(801),'type':'i32'}],'ops':[],'term':{'id':idnum(802),'kind':'return','value':idnum(801)}});cases.append(p)
        for p in cases:
            with self.subTest(p=p),self.assertRaises(core.Invalid):core.validate(p)
        with self.assertRaisesRegex(core.Invalid,'adım sınırı'):interpreter.run(P,P['functions'][1]['id'],[100],step_limit=20)
    def test_version_identity_and_integrity_cannot_silently_change(self):
        old={'version':1,'class':'Program','functions':[]};self.assertEqual(core.decode(core.encode(old)),old)
        with self.assertRaises(core.Invalid):core.proposed(old,{'kind':'replaceProgram','base_revision':core.revision(old),'program':P})
        changed=copy.deepcopy(P);changed['program_id']=idnum(999)
        with self.assertRaises(core.Invalid):core.proposed(P,{'kind':'replaceProgram','base_revision':core.revision(P),'program':changed})
        bad=core.encode(P);bad=b'PXP1'+bad[4:]
        with self.assertRaises(core.Invalid):core.decode(bad)
        bad=core.encode(P);bad=bad[:-1]+b'x'
        with self.assertRaises(core.Invalid):core.decode(bad)
    def test_provider_selects_pxp2_schema_without_network(self):
        empty={'version':2,'program_id':P['program_id'],'class':'Program','functions':[]}
        edit={'kind':'replaceProgram','base_revision':core.revision(empty),'program':P}
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(edit)}}]}).encode()
        class Opener:
            def open(self,req,timeout):self.request=req;return Response()
        opener=Opener()
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'fake','PROTOTYPE_API_URL':'https://example.invalid','PROTOTYPE_MODEL':'fake'},clear=True),patch('urllib.request.build_opener',return_value=opener):
            self.assertEqual(provider.propose(empty,'toplama döngüsü'),edit)
        message=json.loads(opener.request.data)['messages'][0]['content']
        self.assertIn('cond_branch',message);self.assertIn('block',message)
        with patch.dict(os.environ,{'PROTOTYPE_API_KEY':'fake'},clear=True),patch('urllib.request.build_opener',return_value=opener):
            provider.propose(P,'Toplamı güncelle',provider='nvidia',max_completion_tokens=500)
        self.assertLessEqual(len(opener.request.data),provider.MAX_REQUEST_BYTES)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);program=root/'p.bin';output=root/'proposal.json'
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['init',str(program),'--format','pxp2','--program-id',P['program_id']]),0)
                before=program.read_bytes()
                with patch('prototype.provider.propose',return_value=edit) as model:
                    self.assertEqual(main(['propose',str(program),'--request','toplama döngüsü','--api','--output',str(output)]),0)
                    model.assert_called_once()
                self.assertEqual(program.read_bytes(),before)
