import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
JDK=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home/bin'
CP=(ROOT/'.agent-local/f01-t02/cp.txt').read_text().strip()

class LstTest(unittest.TestCase):
    def test_typed_operations_and_wrong_preimage(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as tmp:
            tmp=Path(tmp); classes=tmp/'classes'; classes.mkdir()
            subprocess.run([str(JDK/'javac'),'-proc:none','-cp',CP,'-d',str(classes),str(ROOT/'baseline/adapters/LstEdit.java'),str(ROOT/'baseline/adapters/LstInspect.java'),str(ROOT/'baseline/adapters/LstNewClass.java')],check=True,capture_output=True)
            cp=str(classes)+os.pathsep+CP
            source=tmp/'Fixture.java'; source.write_text('class Fixture {\n int n(int v) { return v; }\n}\n')
            def inspect():
                return subprocess.run([str(JDK/'java'),'-cp',cp,'LstInspect',str(source)],check=True,capture_output=True,text=True).stdout.splitlines()
            listing=inspect(); m=[x.split('\t') for x in listing if x.startswith('M\t') and '\tn\t' in x][0]
            digest=hashlib.sha256(source.read_bytes()).hexdigest(); snippet=tmp/'body'; snippet.write_text('{ return v + 1; }')
            cmd=[str(JDK/'java'),'-cp',cp,'LstEdit',str(source),digest,'replace_body','Fixture','n',m[3],m[4],str(snippet)]
            p=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr); self.assertIn('return v + 1;',source.read_text())
            p=subprocess.run(cmd,capture_output=True,text=True); self.assertNotEqual(p.returncode,0)
            listing=inspect(); st=[x.split('\t') for x in listing if x.startswith('S\tFixture\tn\t')][0]
            digest=hashlib.sha256(source.read_bytes()).hexdigest(); snippet.write_text('return v + 2;')
            cmd=[str(JDK/'java'),'-cp',cp,'LstEdit',str(source),digest,'replace_statement','Fixture','n',st[3],st[5],str(snippet),st[4]]
            p=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr); self.assertIn('return v + 2;',source.read_text())
            listing=inspect(); c=[x.split('\t') for x in listing if x.startswith('C\tFixture\t')][0]
            digest=hashlib.sha256(source.read_bytes()).hexdigest(); snippet.write_text('int twice(int v) { return v * 2; }')
            cmd=[str(JDK/'java'),'-cp',cp,'LstEdit',str(source),digest,'add_method','Fixture','twice','',c[2],str(snippet)]
            p=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr); self.assertIn('int twice',source.read_text())
            created=tmp/'Other.java'; snippet.write_text('class Other { int value() { return 7; } }')
            newcmd=[str(JDK/'java'),'-cp',cp,'LstNewClass',str(created),'Other',str(snippet)]
            p=subprocess.run(newcmd,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr); self.assertIn('class Other',created.read_text())
            self.assertNotEqual(subprocess.run(newcmd,capture_output=True).returncode,0)
            subprocess.run([str(JDK/'javac'),'-proc:none','-d',str(classes),str(source),str(created)],check=True,capture_output=True)

if __name__=='__main__': unittest.main()
