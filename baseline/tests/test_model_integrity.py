import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from baseline.model_integrity import _verify_files,verify_9b
ROOT=Path(__file__).resolve().parents[2]
class ModelIntegrityTest(unittest.TestCase):
    def test_hash_inventory_size_and_links(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d)/'model';root.mkdir();p=root/'a';p.write_bytes(b'example'); meta={'a':{'size':7,'sha256':hashlib.sha256(b'example').hexdigest()}}
            self.assertEqual(_verify_files(root,meta,20),7)
            with self.assertRaises(ValueError): _verify_files(root,meta,6)
            p.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'digest mismatch'): _verify_files(root,meta,20)
            p.unlink(); outside=Path(d)/'outside'; outside.write_bytes(b'example'); os.link(outside,p)
            with self.assertRaisesRegex(ValueError,'unsafe artifact'): _verify_files(root,meta,20)
            p.unlink();p.symlink_to(outside)
            with self.assertRaises(OSError): _verify_files(root,meta,20)
    def test_incomplete_manifest_rejected_without_download(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            with self.assertRaisesRegex(ValueError,'identity mismatch'): verify_9b(d,{'model':'other','revision':'x','files':{}})
    def test_predownload_identity_contains_only_known_hashes(self):
        from baseline.model_integrity import verify_identity
        identity=json.loads((ROOT/'docs/experiments/F03-T04-model-identity.json').read_text())
        self.assertTrue(verify_identity(identity))
        self.assertNotIn('sha256',identity['files']['vocab.json'])
        identity['files']['vocab.json']['sha256']=None
        with self.assertRaisesRegex(ValueError,'identity metadata mismatch'):verify_identity(identity)
    def test_provider_git_blob_identity_is_distinct_from_sha256(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d);data=b'example';(root/'a').write_bytes(data)
            meta={'a':{'size':len(data),'sha256':hashlib.sha256(data).hexdigest()}}
            oid=hashlib.sha1(b'blob 7\0'+data).hexdigest()
            self.assertEqual(_verify_files(root,meta,20,{'a':(7,oid)}),7)
            with self.assertRaisesRegex(ValueError,'Git blob mismatch'): _verify_files(root,meta,20,{'a':(7,'0'*40)})
            with self.assertRaisesRegex(ValueError,'Git blob size mismatch'): _verify_files(root,meta,20,{'a':(6,oid)})
    def test_all_task_owned_files_count_and_symlink_fail(self):
        from baseline.model_integrity import task_storage_bytes
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d);(root/'cache').mkdir();(root/'cache'/'piece').write_bytes(b'12345');(root/'output').write_bytes(b'123')
            self.assertEqual(task_storage_bytes(root,8),8)
            with self.assertRaisesRegex(ValueError,'limit exceeded'): task_storage_bytes(root,7)
            (root/'link').symlink_to(root/'output')
            with self.assertRaisesRegex(ValueError,'unsafe task storage'): task_storage_bytes(root,8)

    def test_stat_snapshot_changes_and_rejects_symlink(self):
        from baseline.model_integrity import FILES,artifact_snapshot
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            root=Path(d)
            for name in FILES: (root/name).write_bytes(b'a')
            first=artifact_snapshot(root)
            (root/'README.md').write_bytes(b'changed')
            self.assertNotEqual(first,artifact_snapshot(root))
            (root/'README.md').unlink();(root/'README.md').symlink_to(root/'config.json')
            with self.assertRaisesRegex(ValueError,'unsafe model artifact'): artifact_snapshot(root)

    def test_headroom_rejects_insufficient_free_space(self):
        from baseline.model_integrity import require_task_headroom
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            with patch('shutil.disk_usage',return_value=SimpleNamespace(free=0)):
                with self.assertRaisesRegex(ValueError,'insufficient free disk'): require_task_headroom(d,1)

class LocalStorageScopeTest(unittest.TestCase):
    def test_overlaps_count_once_and_unapproved_links_fail_closed(self):
        import os,tempfile
        from pathlib import Path
        from baseline.model_integrity import _measure_scoped_paths
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();sub=root/'sub';sub.mkdir();item=sub/'one';item.write_bytes(b'abcde');(root/'other').write_bytes(b'123')
            self.assertEqual(_measure_scoped_paths([root,sub,item],8),8)
            with self.assertRaisesRegex(ValueError,'limit exceeded'):_measure_scoped_paths([root],7)
            link=root/'link';link.symlink_to('sub')
            with self.assertRaisesRegex(ValueError,'symlink'):_measure_scoped_paths([root],100)
            self.assertEqual(_measure_scoped_paths([root],100,allowed_links={str(link):'sub'}),8+len('sub'))
            link.unlink();os.link(item,root/'hardlink')
            with self.assertRaisesRegex(ValueError,'unsafe'):_measure_scoped_paths([root],100)
            self.assertEqual(item.read_bytes(),b'abcde')
    def test_local_classpath_requires_task_owned_classes_and_exact_jars(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from baseline import model_integrity as m
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();classes=root/'classes';classes.mkdir();jar=root/'fixed.jar';jar.write_bytes(b'x')
            with patch.object(m,'LOCAL_TASK_ROOT',root),patch.object(m,'local_jar_paths',return_value=[jar]),patch('baseline.runtime_integrity.require_classes'),patch('baseline.runtime_integrity.require_runtime'):
                m.require_local_classpath(str(classes)+os.pathsep+str(jar))
                for bad in (str(classes),str(classes)+os.pathsep+str(jar)+os.pathsep+'/tmp/extra',str(root.parent)+os.pathsep+str(jar)):
                    with self.subTest(bad=bad),self.assertRaises(ValueError):m.require_local_classpath(bad)
                alias=root/'alias';alias.symlink_to(classes)
                with self.assertRaises(ValueError):m.require_local_classpath(str(alias)+os.pathsep+str(jar))
    def test_download_preflight_counts_full_model_and_refuses_existing(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from baseline import model_integrity as m
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();identity={'files':{'one':{'size':100},'two':{'size':50}}}
            with patch.object(m,'LOCAL_TASK_ROOT',root),patch.object(m,'verify_identity'),patch.object(m,'require_local_headroom',return_value=20) as headroom:
                result=m.local_download_preflight(identity,scratch_reserve=10)
                headroom.assert_called_once_with(160);self.assertEqual(result['projected_scoped_bytes'],180)
                self.assertFalse(result['download_authorized']);self.assertFalse(result['hard_quota'])
                (root/'model-9b').mkdir()
                with self.assertRaises(ValueError):m.local_download_preflight(identity,scratch_reserve=10)

class LocalDependencyIntegrityTest(unittest.TestCase):
    def test_all_selected_jars_are_hashed_and_cp_order_is_fixed(self):
        import hashlib,json,os,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from baseline import model_integrity as m
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();evidence=root/'docs/evidence/F01-T02';evidence.mkdir(parents=True)
            jars=root/'jars';jars.mkdir();agent=root/'.agent-local/f01-t02';agent.mkdir(parents=True)
            selected=[f'example:artifact{i}:1' for i in range(41)];entries=[];paths=[]
            for i,identity in enumerate(selected):
                name=identity.replace(':','-')+'.jar';data=str(i).encode();path=jars/name;path.write_bytes(data);paths.append(str(path))
                entries.append({'id':identity,'artifact_file_sha256':{name:hashlib.sha256(data).hexdigest()}})
            (evidence/'classpath.json').write_text(json.dumps({'selected':selected}))
            (evidence/'dependencies.json').write_text(json.dumps({'entries':entries}))
            (agent/'cp.txt').write_text(os.pathsep.join(paths))
            with patch.object(m,'REPO_ROOT',root),patch.object(m,'LOCAL_JARS',jars):
                self.assertEqual([str(p) for p in m.local_jar_paths()],paths)
                Path(paths[20]).write_bytes(b'tampered')
                with self.assertRaisesRegex(ValueError,'digest mismatch'):m.local_jar_paths()
                Path(paths[20]).write_bytes(b'20');(agent/'cp.txt').write_text(os.pathsep.join(reversed(paths)))
                with self.assertRaisesRegex(ValueError,'classpath differs'):m.local_jar_paths()
