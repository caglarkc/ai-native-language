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
  self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name); records=[]
  for i in range(3):
   family='family'+str(i);(self.base/family).mkdir();(self.base/family/'license').write_bytes(b'license');files=[]
   for j in range(4):
    b=('class Example%d%d { int value = %d; int answer(){ return value + 3; } }'%(i,j,i*4+j)).encode();locator=family+'/item'+str(j);(self.base/locator).write_bytes(b)
    files.append({'locator':locator,'bytes':len(b),'sha256':v.digest(b),'id':locator,'review_started_at':'2026-01-01T00:00:00+00:00','review_completed_no_later_than':'2026-01-02T00:00:00Z','review_completion_evidence':'f02_collector_sequential_execution'})
   records.append({'id':family,'license_sha256':v.digest(b'license'),'permissions':{'local_download':'allowed','evaluate':'allowed'},'fork':False,'rights_decision_time':'2026-01-02T00:00:00Z','materialization_time':'2026-01-03T00:00:00+00:00','commit_time':'2025-02-01T00:00:00Z','revision':'a'*40,'license':'Apache-2.0','upstream':'owner/'+family,'files':files})
  self.manifest={'records':records,'lineage_review':[{'id':r['id']} for r in records]}
 def tearDown(self):self.temp.cleanup()
 def assert_resealed_rejected(self,m):
  raw=json.dumps(m).encode();seal=v.make_seal(raw,m);v.verify_seal(seal,raw,m)
  with self.assertRaises(ValueError):v.verify_manifest(m,self.base)
 def test_valid(self):v.verify_manifest(self.manifest,self.base)
 def test_rights(self):
  for value in ('denied','pending','unknown',None):
   m=copy.deepcopy(self.manifest);m['records'][0]['permissions']['local_download']=value;self.assert_resealed_rejected(m)
  m=copy.deepcopy(self.manifest);del m['records'][0]['permissions']['evaluate'];self.assert_resealed_rejected(m)
  m=copy.deepcopy(self.manifest);m['records'][0]['permissions']['evaluate']='denied';self.assert_resealed_rejected(m)
 def test_hash(self):
  for bad in ('0'*64,None):
   m=copy.deepcopy(self.manifest);m['records'][0]['files'][0]['sha256']=bad
   if bad is None:del m['records'][0]['files'][0]['sha256']
   with self.assertRaises(ValueError):v.verify_manifest(m,self.base)
 def test_time(self):
  for field,value in [('commit_time','2024-01-01T00:00:00Z'),('commit_time','2025-01-01T00:00:00'),('commit_time','2025-01-01T00:30:00+01:00'),('rights_decision_time','invalid'),('materialization_time',None),('rights_decision_time','2026-01-04T00:00:00Z')]:
   m=copy.deepcopy(self.manifest);m['records'][0][field]=value;self.assert_resealed_rejected(m)
  m=copy.deepcopy(self.manifest);m['records'][0]['files'][0]['review_completed_no_later_than']='2026-01-04T00:00:00Z';self.assert_resealed_rejected(m)
  m=copy.deepcopy(self.manifest);m['records'][0]['files'][0]['review_started_at']=None;self.assert_resealed_rejected(m)
  m=copy.deepcopy(self.manifest);m['records'][0]['files'][0]['review_completion_evidence']='unsupported';self.assert_resealed_rejected(m)
 def test_family_and_duplicates(self):
  m=copy.deepcopy(self.manifest);m['records'][1]['upstream']=m['records'][0]['upstream'];self.assert_resealed_rejected(m)
  for key in ('id','locator','sha256'):
   m=copy.deepcopy(self.manifest);m['records'][0]['files'][1][key]=m['records'][0]['files'][0][key];self.assert_resealed_rejected(m)
  m=copy.deepcopy(self.manifest);m['records'][0]['files']=[copy.deepcopy(m['records'][0]['files'][0]) for _ in range(4)];self.assert_resealed_rejected(m)
 def test_seal(self):
  b=json.dumps(self.manifest).encode();s=v.make_seal(b,self.manifest);s['manifest_sha256']='0'*64
  with self.assertRaises(ValueError):v.verify_seal(s,b,self.manifest)
 def test_exact_whitespace_rename_shingle_short(self):
  p=self.base/'original';q=self.base/'renamed';p.write_text('class Example { int value = 123; int answer(){ return value + 3; } }');q.write_bytes(p.read_bytes());self.assertTrue(a.compare(a.fingerprint(p),a.fingerprint(q))['exact'])
  q.write_text('class  Example {\nint value = 123; int answer ( ) { return value + 3; } }');self.assertTrue(a.compare(a.fingerprint(p),a.fingerprint(q))['candidate'])
  q.write_text('class Example { int value = 123; int answer(){ return value + 3; } } extra tail words are appended');self.assertTrue(a.compare(a.fingerprint(p),a.fingerprint(q))['candidate'])
  q.write_text('x')
  with self.assertRaises(ValueError):a.fingerprint(q)
if __name__=='__main__':unittest.main()
