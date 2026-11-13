import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from experiments.eo68 import sandbox

class Isolation(unittest.TestCase):
 def test_task_owned_canary_and_network_and_subprocess(self):
  with tempfile.TemporaryDirectory(dir=sandbox.TASK) as d:
   root=Path(d);inputs=root/'inputs';classes=root/'classes';tmp=root/'tmp'
   for p in (inputs,classes,tmp):p.mkdir()
   secret=root/'innocent-canary';secret.write_text('not-private')
   source='''import java.nio.file.*;import java.net.*;public class Probe { public static void main(String[] a) throws Exception { int denied=0; try { Files.readString(Path.of(a[0])); } catch(Exception e) { denied++; } try { new Socket("127.0.0.1",12345); } catch(SecurityException e) { denied++; } catch(java.net.SocketException e) { denied++; } try { new ProcessBuilder(a[1],"-version").start(); } catch(Exception e) { denied++; } try { Files.writeString(Path.of(a[2]),"x"); } catch(Exception e) { denied++; } System.out.println(denied); } }'''
   (inputs/'Probe.java').write_text(source)
   javac=[str(sandbox.JDK/'bin/javac'),'-proc:none','-d',str(classes),str(inputs/'Probe.java')]
   subprocess.run(javac,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=20)
   cmd=['/usr/bin/sandbox-exec','-p',sandbox.profile([classes,inputs],[tmp]),str(sandbox.JDK/'bin/java'),'-Xint','-Xmx128m','-Duser.home='+str(tmp),'-Djava.io.tmpdir='+str(tmp),'-cp',str(classes),'Probe',str(secret),str(sandbox.JDK/'bin/java'),str(inputs/'Probe.java')]
   r=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,env={'PATH':'/usr/bin:/bin','TMPDIR':str(tmp)})
   self.assertEqual((r.returncode,r.stdout),(0,b'4\n'),r.stderr)
   self.assertEqual(secret.read_text(),'not-private');self.assertEqual((inputs/'Probe.java').read_text(),source)
