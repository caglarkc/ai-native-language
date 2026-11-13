import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('v',Path('scripts/f02_split_verify.py'));v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
spec=importlib.util.spec_from_file_location('a',Path('scripts/f02_split_audit.py'));a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)

class Controls(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name)
  (self.base/'family').mkdir(); (self.base/'family'/'license').write_bytes(b'license')
  b=b'class Example { int value = 123; int answer(){ return value + 3; } }';(self.base/'x').write_bytes(b)
  self.record={'id':'family','license_sha256':v.digest(b'license'),'rights_scope':'test', 'fork':False,'rights_decision_time':'2026-01-01','materialization_time':'2026-01-02','commit_time':'2025-02-01T00:00:00Z','revision':'a'*40,'license':'Apache-2.0','upstream':'a/b','files':[{'locator':'x','bytes':len(b),'sha256':v.digest(b),'id':str(i)} for i in range(4)]}
 def tearDown(self):self.temp.cleanup()
 def test_rights_missing(self):
  x=copy.deepcopy(self.record);del x['rights_decision_time']
  with self.assertRaises(ValueError):v.verify_record(x,self.base)
 def test_hash_and_time(self):
  x=copy.deepcopy(self.record);x['files'][0]['sha256']='0'*64
  with self.assertRaises(ValueError):v.verify_record(x,self.base)
  x=copy.deepcopy(self.record);del x['files'][0]['sha256']
  with self.assertRaises(ValueError):v.verify_record(x,self.base)
  x=copy.deepcopy(self.record);x['commit_time']='2024-01-01T00:00:00Z'
  with self.assertRaises(ValueError):v.verify_record(x,self.base)
 def test_family(self):
  m={'records':[self.record,self.record,self.record],'lineage_review':[1]}
  with self.assertRaises(ValueError):v.verify_manifest(m,self.base)
 def test_seal(self):
  m={'records':[self.record]};b=json.dumps(m).encode();s=v.make_seal(b,m);s['manifest_sha256']='0'*64
  with self.assertRaises(ValueError):v.verify_seal(s,b,m)
 def test_exact_whitespace_rename_shingle_short(self):
  p=self.base/'x';q=self.base/'renamed';q.write_bytes(p.read_bytes());self.assertTrue(a.compare(a.fingerprint(p),a.fingerprint(q))['exact'])
  q.write_text('class  Example {\nint value = 123; int answer ( ) { return value + 3; } }');self.assertTrue(a.compare(a.fingerprint(p),a.fingerprint(q))['candidate'])
  q.write_text('class Example { int value = 123; int answer(){ return value + 3; } } extra tail words are appended');self.assertTrue(a.compare(a.fingerprint(p),a.fingerprint(q))['candidate'])
  q.write_text('x');
  with self.assertRaises(ValueError):a.fingerprint(q)
if __name__=='__main__':unittest.main()
