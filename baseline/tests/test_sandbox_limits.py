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
class AssertionCanary { public static void main(String[] a) { assert false; } }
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
    def test_callers_cannot_override_jvm_or_javac_options(self):
        TASK_ROOT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TASK_ROOT) as d:
            root=Path(d);read=root/'read';read.mkdir();scratch=root/'scratch';scratch.mkdir();classes=read/'classes';classes.mkdir();empty=scratch/'empty';empty.mkdir();out=scratch/'out';out.mkdir()
            source=read/'LimitCanary.java';source.write_text(JAVA); (read/'Other.java').write_text('class Other {}'); link=read/'Link.java';link.symlink_to(source)
            java_args=['-cp',str(classes),'AssertionCanary']
            javac_args=['--release','21','-classpath',str(empty),'-d',str(out),str(source)]
            with patch('baseline.sandbox.guard.require_ready'),patch('subprocess.Popen') as popen:
                for option in ('-ea','-enableassertions','--enable-preview','--','-Xmx8g','-Duser.home=/'):
                    with self.subTest(option=option),self.assertRaises(ValueError): observe('java',[option,*java_args],[read],scratch,task='canary',timeout=1,rss_limit_bytes=64*1024**2)
                    with self.subTest(javac=option),self.assertRaises(ValueError): observe('javac',[option,*javac_args],[read],scratch,task='canary',timeout=1,rss_limit_bytes=64*1024**2)
                for bad in ([*java_args,'-ea'],['-cp',str(classes),'--'],['-cp',str(classes),'OtherClass']):
                    with self.subTest(bad=bad),self.assertRaises(ValueError): observe('java',bad,[read],scratch,task='canary',timeout=1,rss_limit_bytes=64*1024**2)
                with self.assertRaises(ValueError): observe('javac',[*javac_args,'--'],[read],scratch,task='canary',timeout=1,rss_limit_bytes=64*1024**2)
                for badsource in (read/'Other.java',link,source):
                    bad=javac_args[:-1]+[str(badsource),str(source)]
                    with self.subTest(badsource=badsource),self.assertRaises(ValueError): observe('javac',bad,[read],scratch,task='canary',timeout=1,rss_limit_bytes=64*1024**2)
                with self.assertRaises(ValueError): observe('java',['-cp',str(classes)+':/tmp','AssertionCanary'],[read],scratch,task='canary',timeout=1,rss_limit_bytes=64*1024**2)
                popen.assert_not_called()
    def test_trusted_timeout_output_and_sampled_rss(self):
        TASK_ROOT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TASK_ROOT) as d:
            root=Path(d);read=root/'read';read.mkdir();scratch=root/'scratch';scratch.mkdir();classes=read/'classes';classes.mkdir()
            source=read/'LimitCanary.java';source.write_text(JAVA)
            subprocess.run([str(JDK/'bin/javac'),'-proc:none','--release','21','-d',str(classes),str(source)],check=True,capture_output=True,timeout=30)
            marker=scratch/'late'
            def run(mode,timeout,rss,cap=16384):
                args=['-cp',str(classes),'LimitCanary',mode,str(marker)]
                return observe('java',args,[read],scratch,task='canary',timeout=timeout,rss_limit_bytes=rss,output_limit_bytes=cap)
            with patch('baseline.sandbox.guard.require_ready'):
                empty=scratch/'empty';empty.mkdir();compiled=scratch/'compiled';compiled.mkdir()
                compile_result=observe('javac',['--release','21','-classpath',str(empty),'-d',str(compiled),str(source)],[read],scratch,task='canary',timeout=10,rss_limit_bytes=256*1024**2)
                self.assertEqual(compile_result['status'],'completed');self.assertTrue((compiled/'AssertionCanary.class').is_file())
                assertion=observe('java',['-cp',str(classes),'AssertionCanary'],[read],scratch,task='canary',timeout=5,rss_limit_bytes=256*1024**2)
                self.assertEqual(assertion['status'],'completed');self.assertEqual(assertion['assertions'],'disabled')
                timed=run('sleep',.4,256*1024**2)
                self.assertEqual(timed['status'],'timeout');self.assertGreater(timed['rss_samples'],0);self.assertFalse(marker.exists())
                time.sleep(1.7);self.assertFalse(marker.exists())
                flood=run('flood',5,256*1024**2,4096)
                self.assertEqual(flood['status'],'output_limit');self.assertLessEqual(len(flood['stdout']),4096)
                memory=run('ram',5,64*1024**2)
                self.assertEqual(memory['status'],'rss_limit');self.assertGreaterEqual(memory['peak_direct_child_rss_bytes'],64*1024**2)
                self.assertFalse(marker.exists())
                self.assertIsNone(memory['native_memory_hard_limit'])
    def test_task_source_sets_and_oracle_launcher_are_exact(self):
        TASK_ROOT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TASK_ROOT) as d:
            root=Path(d);read=root/'read';read.mkdir();scratch=root/'scratch';scratch.mkdir();empty=scratch/'empty';empty.mkdir();classes=scratch/'classes';classes.mkdir()
            for name in ('AccessPolicy.java','VisibleTest.java','Probe.java','Launcher.java'): (read/name).write_text('class Placeholder {}')
            with patch('baseline.sandbox.guard.require_ready'),patch('subprocess.Popen') as popen:
                base=['--release','21','-classpath',str(empty),'-d',str(classes)]
                for names in (['AccessPolicy.java'],['AccessPolicy.java','Probe.java'],['AccessPolicy.java','VisibleTest.java','Probe.java']):
                    with self.subTest(names=names),self.assertRaises(ValueError): observe('javac',base+[str(read/name) for name in names],[read],scratch,task='access',timeout=1,rss_limit_bytes=64*1024**2)
                for args in (['-cp',str(classes),'Launcher','-ea','x'],['-cp',str(classes),'Launcher','a'*48,'--'],['-cp',str(classes),'VisibleTest','extra']):
                    with self.subTest(args=args),self.assertRaises(ValueError): observe('java',args,[read],scratch,task='access',timeout=1,rss_limit_bytes=64*1024**2)
                popen.assert_not_called()
    def test_task_visible_and_oracle_commands_execute(self):
        TASK_ROOT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TASK_ROOT) as d:
            root=Path(d);read=root/'read';read.mkdir();scratch=root/'scratch';scratch.mkdir();empty=scratch/'empty';empty.mkdir()
            visible=scratch/'visible';visible.mkdir();oracle=scratch/'oracle';oracle.mkdir()
            sources={'AccessPolicy.java':'class AccessPolicy {}',
                     'VisibleTest.java':'class VisibleTest { public static void main(String[] a) throws Exception { Thread.sleep(150); } }',
                     'Probe.java':'class Probe {}',
                     'Launcher.java':'class Launcher { public static void main(String[] a) throws Exception { Thread.sleep(150); System.out.print(a[1]); } }'}
            for name,content in sources.items(): (read/name).write_text(content)
            def run(program,args):
                return observe(program,args,[read],scratch,task='access',timeout=15,rss_limit_bytes=256*1024**2)
            with patch('baseline.sandbox.guard.require_ready'):
                for destination,names in ((visible,('AccessPolicy.java','VisibleTest.java')),(oracle,('AccessPolicy.java','Probe.java','Launcher.java'))):
                    result=run('javac',['--release','21','-classpath',str(empty),'-d',str(destination),*[str(read/name) for name in names]])
                    self.assertEqual(result['status'],'completed')
                self.assertEqual(run('java',['-cp',str(visible),'VisibleTest'])['status'],'completed')
                result=run('java',['-cp',str(oracle),'Launcher','a'*48,'other-root'])
                self.assertEqual(result['status'],'completed');self.assertEqual(result['stdout'],b'other-root')
