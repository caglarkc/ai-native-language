import hashlib,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from baseline import runtime_integrity as r

class RuntimeIntegrityTest(unittest.TestCase):
    def test_exact_inventory_detects_changed_added_missing_and_links(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();(root/'file').write_bytes(b'good');expected=r.tree(root)
            (root/'file').write_bytes(b'evil');self.assertNotEqual(r.tree(root),expected)
            (root/'file').write_bytes(b'good');(root/'extra').write_bytes(b'x');self.assertNotEqual(r.tree(root),expected)
            (root/'extra').unlink();(root/'file').unlink();self.assertNotEqual(r.tree(root),expected)
            (root/'file').symlink_to('/tmp');self.assertNotEqual(r.tree(root),expected)
    def test_classes_bound_to_all_sources_and_exact_output(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();classes=root/'classes';classes.mkdir();(classes/'LstInspect.class').write_bytes(b'compiled')
            sources={}
            for name in r.SOURCES:
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(name);sources[name]=hashlib.sha256(path.read_bytes()).hexdigest()
            data={'schema':'1.0','trees':{},'packages':[],'sources':sources,'classes':r.tree(classes)}
            mf=root/'manifest.json';mf.write_text(json.dumps(data))
            with patch.object(r,'ROOT',root),patch.object(r,'MANIFEST',mf):
                self.assertTrue(r.require_classes(classes))
                (classes/'LstInspect.class').write_bytes(b'forged!!')
                with self.assertRaises(ValueError):r.require_classes(classes)
                (classes/'LstInspect.class').write_bytes(b'compiled');(classes/'extra').write_text('x')
                with self.assertRaises(ValueError):r.require_classes(classes)
                (classes/'extra').unlink();(root/r.SOURCES[0]).write_text('changed')
                with self.assertRaises(ValueError):r.require_classes(classes)
    def test_runtime_detects_same_size_module_mutation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();dirs=[root/x for x in ('jdk','venv','python')]
            for p in dirs:p.mkdir();(p/'module').write_bytes(b'good')
            (dirs[0]/'bin').mkdir();(dirs[1]/'bin').mkdir();(dirs[2]/'bin').mkdir()
            (dirs[2]/'bin/python3.14').write_bytes(b'python');(dirs[1]/'bin/python').symlink_to(dirs[2]/'bin/python3.14')
            data={'schema':'1.0','trees':dict(zip(('jdk','venv','python'),map(r.tree,dirs))),'packages':[],'sources':{},'classes':{}}
            mf=root/'manifest';mf.write_text(json.dumps(data))
            with patch.object(r,'MANIFEST',mf),patch.object(r,'JDK',dirs[0]),patch.object(r,'VENV',dirs[1]),patch.object(r,'PYTHON',dirs[2]):
                self.assertTrue(r.require_runtime());(dirs[1]/'module').write_bytes(b'evil')
                with self.assertRaisesRegex(ValueError,'venv'):r.require_runtime()
