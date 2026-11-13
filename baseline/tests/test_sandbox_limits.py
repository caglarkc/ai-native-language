"""Trusted synthetic canaries only; sandbox guard remains disabled."""
from pathlib import Path
import subprocess
import time
import tempfile
import unittest
from unittest.mock import patch
from baseline.sandbox.limits import observe
from baseline.sandbox.profile import JDK,TASK_ROOT

JAVA='''import java.nio.file.*;import java.util.*;
class LimitCanary { public static void main(String[] a) throws Exception {
 if(a[0].equals("flood")){System.out.print("x".repeat(1000000));Thread.sleep(2000);}
 if(a[0].equals("sleep")){Thread.sleep(1600);Files.writeString(Path.of(a[1]),"late");}
 if(a[0].equals("ram")){List<byte[]> x=new ArrayList<>();for(int i=0;i<24;i++){x.add(new byte[4*1024*1024]);Thread.sleep(40);}Files.writeString(Path.of(a[1]),"late");}
} }'''

class SandboxLimitsTest(unittest.TestCase):
    def test_guard_is_closed_before_subprocess(self):
        with patch('subprocess.Popen') as popen:
            with self.assertRaisesRegex(RuntimeError,'sandbox has not passed'): observe('java',[],[],Path('/unused'),timeout=1,rss_limit_bytes=64*1024**2)
            popen.assert_not_called()
    def test_callers_cannot_override_jvm_limits(self):
        with patch('baseline.sandbox.guard.require_ready'):
            with self.assertRaisesRegex(ValueError,'options are fixed'):
                observe('java',['-Xmx8g'],[],Path('/unused'),timeout=1,rss_limit_bytes=64*1024**2)
            with self.assertRaisesRegex(ValueError,'options are fixed'):
                observe('javac',['-proc:only'],[],Path('/unused'),timeout=1,rss_limit_bytes=64*1024**2)
    def test_trusted_timeout_output_and_sampled_rss(self):
        TASK_ROOT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TASK_ROOT) as d:
            root=Path(d);read=root/'read';read.mkdir();scratch=root/'scratch';scratch.mkdir();classes=read/'classes';classes.mkdir()
            source=read/'LimitCanary.java';source.write_text(JAVA)
            subprocess.run([str(JDK/'bin/javac'),'-proc:none','--release','21','-d',str(classes),str(source)],check=True,capture_output=True,timeout=30)
            marker=scratch/'late'
            def run(mode,timeout,rss,cap=16384):
                args=['-cp',str(classes),'LimitCanary',mode,str(marker)]
                return observe('java',args,[read],scratch,timeout=timeout,rss_limit_bytes=rss,output_limit_bytes=cap)
            with patch('baseline.sandbox.guard.require_ready'):
                timed=run('sleep',.4,256*1024**2)
                self.assertEqual(timed['status'],'timeout');self.assertGreater(timed['rss_samples'],0);self.assertFalse(marker.exists())
                time.sleep(1.7);self.assertFalse(marker.exists())
                flood=run('flood',5,256*1024**2,4096)
                self.assertEqual(flood['status'],'output_limit');self.assertLessEqual(len(flood['stdout']),4096)
                memory=run('ram',5,64*1024**2)
                self.assertEqual(memory['status'],'rss_limit');self.assertGreaterEqual(memory['peak_direct_child_rss_bytes'],64*1024**2)
                self.assertFalse(marker.exists())
                self.assertIsNone(memory['native_memory_hard_limit'])
