import difflib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments.eo68 import adapter,runner,sandbox
from prototype import core

class Benchmark(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.source=(runner.TASK/'kruskal.java').read_bytes();cls.issue=(runner.TASK/'issue.txt').read_text()
 def test_equal_context_and_limits(self):
  a,b=(json.loads(runner.pack(self.source,self.issue,k)) for k in ('diff','graph'))
  self.assertEqual(a['messages'][1],b['messages'][1]);self.assertEqual(a['max_tokens'],2048);self.assertEqual(a['reasoning_effort'],'none')
  self.assertEqual((a['model'],a['max_tokens']),(b['model'],b['max_tokens']))
  self.assertIn('counts must exactly count',a['messages'][0]['content'])
  for required in ('base_revision','replaceProgram','program','32-digit','same block','const'):
   self.assertIn(required,b['messages'][0]['content'])
  self.assertLess(len(runner.pack(self.source,self.issue,'diff')),16000)
 def test_diff_preimage_and_escape(self):
  fixed=self.source.replace(b'this.weight - compareEdge.weight',b'Integer.compare(this.weight, compareEdge.weight)')
  diff=''.join(difflib.unified_diff(self.source.decode().splitlines(True),fixed.decode().splitlines(True),fromfile='a/kruskal.java',tofile='b/kruskal.java'))
  self.assertEqual(adapter.diff_apply(self.source,diff),fixed)
  with self.assertRaises(core.Invalid):adapter.diff_apply(self.source,diff.replace('this.weight - compareEdge.weight','this.weight + compareEdge.weight'))
  outside=fixed.replace(b'class Edge',b'class Exxx')
  diff=''.join(difflib.unified_diff(self.source.decode().splitlines(True),outside.decode().splitlines(True),fromfile='a/kruskal.java',tofile='b/kruskal.java'))
  with self.assertRaises(core.Invalid):adapter.diff_apply(self.source,diff)
 def test_graph_bridge_original_and_stale(self):
  graph=adapter.original_graph(self.source);p={'base_revision':core.revision(graph),'kind':'replaceProgram','program':graph}
  candidate=adapter.integrate(self.source,p);prefix,suffix=adapter.parts(self.source)
  self.assertTrue(candidate.startswith(prefix) and candidate.endswith(suffix))
  p['base_revision']='0'*64
  with self.assertRaises(core.Invalid):adapter.integrate(self.source,p)
 def test_baseline_fails_and_trusted_fix_passes(self):
  fixed=self.source.replace(b'this.weight - compareEdge.weight',b'Integer.compare(this.weight, compareEdge.weight)')
  for src,status in ((self.source,'failed'),(fixed,'pass')):
   with tempfile.TemporaryDirectory(dir=runner.TASK) as tmp:
    r=sandbox.run(src,Path(tmp));self.assertEqual(r['status'],status,repr(r))
 def test_graph_preserves_baseline_failure(self):
  g=adapter.original_graph(self.source);p={'base_revision':core.revision(g),'kind':'replaceProgram','program':g}
  with tempfile.TemporaryDirectory(dir=runner.TASK) as tmp:
   r=sandbox.run(adapter.integrate(self.source,p),Path(tmp));self.assertEqual(r['status'],'failed',repr(r))
 def test_graph_real_comparator_on_original_edge(self):
  g=adapter.original_graph(self.source);f=g['functions'][0];i=adapter.I
  f['blocks']=[
   {'id':i(3),'params':[{'id':i(4),'type':'i32'},{'id':i(5),'type':'i32'}],
    'ops':[{'id':i(6),'opcode':'lt','type':'bool','inputs':[i(4),i(5)]}],
    'term':{'id':i(7),'kind':'cond_branch','condition':i(6),'if_true':{'target':i(8),'args':[]},'if_false':{'target':i(11),'args':[i(4),i(5)]}}},
   {'id':i(8),'params':[],'ops':[{'id':i(9),'opcode':'const','type':'i32','value':-1}],'term':{'id':i(10),'kind':'return','value':i(9)}},
   {'id':i(11),'params':[{'id':i(12),'type':'i32'},{'id':i(13),'type':'i32'}],
    'ops':[{'id':i(14),'opcode':'lt','type':'bool','inputs':[i(13),i(12)]}],
    'term':{'id':i(15),'kind':'cond_branch','condition':i(14),'if_true':{'target':i(16),'args':[]},'if_false':{'target':i(19),'args':[]}}},
   {'id':i(16),'params':[],'ops':[{'id':i(17),'opcode':'const','type':'i32','value':1}],'term':{'id':i(18),'kind':'return','value':i(17)}},
   {'id':i(19),'params':[],'ops':[{'id':i(20),'opcode':'const','type':'i32','value':0}],'term':{'id':i(21),'kind':'return','value':i(20)}}]
  original=adapter.original_graph(self.source);p={'base_revision':core.revision(original),'kind':'replaceProgram','program':g}
  with tempfile.TemporaryDirectory(dir=runner.TASK) as tmp:
   r=sandbox.run(adapter.integrate(self.source,p),Path(tmp));self.assertEqual(r['status'],'pass',repr(r))
 def test_usage_missing_is_null(self):
  self.assertTrue(all(v is None for v in runner.usage({}).values()));self.assertIsNone(runner.usage({'prompt_tokens':True})['prompt_tokens'])
 def test_mock_model_full_diff_chain(self):
  fixed=self.source.replace(b'this.weight - compareEdge.weight',b'Integer.compare(this.weight, compareEdge.weight)')
  diff=''.join(difflib.unified_diff(self.source.decode().splitlines(True),fixed.decode().splitlines(True),fromfile='a/kruskal.java',tofile='b/kruskal.java'))
  response=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':diff}}], 'usage':{'prompt_tokens':123,'completion_tokens':45,'total_tokens':168}}).encode()
  with tempfile.TemporaryDirectory(dir=runner.TASK) as tmp:
   p=Path(tmp);(p/'check').mkdir()
   with patch.object(runner,'request',return_value=(response,None)):
    r=runner.run_arm('diff','fake',self.source,self.issue,p,__import__('time').monotonic()+1000)
   self.assertEqual(r['status'],'passed');self.assertEqual(r['usage']['total_tokens'],168)
   self.assertTrue((p/'response.json').exists());self.assertEqual((p/'candidate.java').read_bytes(),fixed)
 def test_mock_graph_chain_preserves_real_baseline_failure(self):
  g=adapter.original_graph(self.source);proposal={'base_revision':core.revision(g),'kind':'replaceProgram','program':g}
  response=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(proposal)}}], 'usage':{'prompt_tokens':1,'completion_tokens':2,'total_tokens':3}}).encode()
  with tempfile.TemporaryDirectory(dir=runner.TASK) as tmp:
   p=Path(tmp);(p/'check').mkdir()
   with patch.object(runner,'request',return_value=(response,None)) as call:
    r=runner.run_arm('graph','fake',self.source,self.issue,p,__import__('time').monotonic()+1000)
   self.assertEqual(call.call_count,1);self.assertEqual(r['status'],'failed');self.assertTrue(r['source_fallback'])
   self.assertEqual(core.decode((p/'updated.pxp2').read_bytes()),g)
 def test_length_is_recorded_without_apply(self):
  response=json.dumps({'choices':[{'finish_reason':'length','message':{'content':'partial'}}]}).encode()
  with tempfile.TemporaryDirectory(dir=runner.TASK) as tmp:
   p=Path(tmp);(p/'check').mkdir()
   with patch.object(runner,'request',return_value=(response,None)):
    r=runner.run_arm('diff','fake',self.source,self.issue,p,__import__('time').monotonic()+1000)
   self.assertEqual(r['status'],'model_length');self.assertFalse((p/'candidate.java').exists())
 def test_provider_failure_is_recorded(self):
  with tempfile.TemporaryDirectory(dir=runner.TASK) as tmp:
   p=Path(tmp);(p/'check').mkdir()
   with patch.object(runner,'request',return_value=(None,{'kind':'transport'})):
    r=runner.run_arm('diff','fake',self.source,self.issue,p,__import__('time').monotonic()+1000)
   self.assertEqual(r['status'],'provider_transport');self.assertTrue((p/'result.json').exists())
if __name__=='__main__':unittest.main()
