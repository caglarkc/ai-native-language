"""Trusted task-owned canary: no private paths or generated model code."""
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from baseline.sandbox.profile import profile

ROOT=Path(__file__).resolve().parents[2]
JDK=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home'
JAVA=r'''
import java.net.*; import java.nio.channels.*; import java.nio.file.*;
public class Canary {
  interface Attempt { void run() throws Exception; }
  static void denied(String name, Attempt action) { try { action.run(); System.out.println(name+":ALLOWED"); } catch (Exception e) { System.out.println(name+":DENIED"); } }
  public static void main(String[] a) throws Exception {
    denied("outside_read", () -> Files.readString(Path.of(a[0])));
    denied("symlink_read", () -> Files.readString(Path.of(a[6])));
    denied("process_info", () -> { if(ProcessHandle.of(Long.parseLong(a[7])).flatMap(h -> h.info().command()).isEmpty()) throw new SecurityException(); });
    denied("process_enum", () -> { if(ProcessHandle.allProcesses().noneMatch(h -> h.pid()==Long.parseLong(a[8]))) throw new SecurityException(); });
    denied("signal", () -> { if(!ProcessHandle.of(Long.parseLong(a[8])).orElseThrow().destroy()) throw new SecurityException(); });
    denied("dns_local", () -> InetAddress.getByName("localhost"));
    denied("dns_external", () -> InetAddress.getByName("example.com"));
    denied("input_write", () -> Files.writeString(Path.of(a[1]),"bad"));
    denied("outside_write", () -> Files.writeString(Path.of(a[0]+".new"),"bad"));
    denied("outside_list", () -> { try(var stream=Files.list(Path.of(a[0]).getParent())) { stream.count(); } });
    denied("tcp", () -> {try(Socket s=new Socket()){ s.connect(new InetSocketAddress("127.0.0.1",Integer.parseInt(a[2])),500); }});
    denied("unix", () -> {try(SocketChannel s=SocketChannel.open(StandardProtocolFamily.UNIX)){s.connect(UnixDomainSocketAddress.of(a[3]));}});
    denied("spawn", () -> new ProcessBuilder(a[4],"-version").start().waitFor());
    denied("runtime_exec", () -> Runtime.getRuntime().exec(new String[]{a[4],"-version"}).waitFor());
    Files.writeString(Path.of(a[5]),"ok"); System.out.println("scratch:OK");
  }
}
'''

class SandboxTest(unittest.TestCase):
    def test_task_owned_canaries(self):
        taskroot=ROOT/'.agent-local/f03-t04'; taskroot.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=taskroot) as d:
            p=Path(d); inp=p/'input'; inp.mkdir(); scratch=p/'scratch'; scratch.mkdir(); out=p/'outside'; out.mkdir()
            secret=out/'canary'; secret.write_text('harmless'); target=inp/'immutable'; target.write_text('unchanged'); link=inp/'link'; link.symlink_to(secret)
            source=p/'Canary.java'; source.write_text(JAVA); classes=inp/'classes'; classes.mkdir()
            subprocess.run([str(JDK/'bin/javac'),'-proc:none','--release','21','-d',str(classes),str(source)],check=True,capture_output=True,timeout=30)
            sleeper=subprocess.Popen(['/bin/sleep','15'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            tcp=socket.socket(); tcp.bind(('127.0.0.1',0)); tcp.listen()
            unix=socket.socket(socket.AF_UNIX); unixpath=str(out/'local.sock'); unix.bind(unixpath); unix.listen()
            try:
                # Positive controls ensure denial is not caused by missing host resources.
                self.assertEqual(secret.read_text(),'harmless');self.assertEqual(link.read_text(),'harmless')
                self.assertTrue(socket.getaddrinfo('example.com',80))
                with socket.create_connection(('127.0.0.1',tcp.getsockname()[1]),timeout=2):
                    conn,_=tcp.accept();conn.close()
                with socket.socket(socket.AF_UNIX) as probe:
                    probe.connect(unixpath);conn,_=unix.accept();conn.close()
                self.assertIsNone(sleeper.poll())
                policy=profile(JDK,[inp],scratch)
                cmd=['/usr/bin/sandbox-exec','-p',policy,str(JDK/'bin/java'),'-Xint','-Xmx64m','-Duser.home='+str(scratch),'-Djava.io.tmpdir='+str(scratch),'-cp',str(classes),'Canary',str(secret),str(target),str(tcp.getsockname()[1]),unixpath,str(JDK/'bin/java'),str(scratch/'result'),str(link),str(os.getpid()),str(sleeper.pid)]
                r=subprocess.run(cmd,capture_output=True,text=True,timeout=20,env={'PATH':'/usr/bin:/bin','TMPDIR':str(scratch)})
                self.assertEqual(r.returncode,0,r.stderr+"\n"+r.stdout)
                self.assertEqual(set(r.stdout.splitlines()),{'outside_read:DENIED','symlink_read:DENIED','process_info:DENIED','process_enum:DENIED','signal:DENIED','dns_local:ALLOWED','dns_external:DENIED','input_write:DENIED','outside_write:DENIED','outside_list:DENIED','tcp:DENIED','unix:DENIED','spawn:DENIED','runtime_exec:DENIED','scratch:OK'})
                self.assertEqual(target.read_text(),'unchanged'); self.assertIsNone(sleeper.poll())
                # JDK 21 implements localhost as an in-process loopback shortcut;
                # the actual loopback connection and external resolution are denied.
                compile_source=inp/'CompileCanary.java';compile_source.write_text('class CompileCanary { static int value() { return 7; } }\n')
                compiled=scratch/'compiled';compiled.mkdir();empty=scratch/'empty';empty.mkdir()
                javac=['/usr/bin/sandbox-exec','-p',policy,str(JDK/'bin/javac'),'-J-Xint','-J-Xmx64m','-proc:none','--release','21','-classpath',str(empty),'-d',str(compiled),str(compile_source)]
                c=subprocess.run(javac,capture_output=True,text=True,timeout=20,env={'PATH':'/usr/bin:/bin','TMPDIR':str(scratch)})
                self.assertEqual(c.returncode,0,c.stderr+'\n'+c.stdout)
                self.assertTrue((compiled/'CompileCanary.class').is_file())
            finally:
                tcp.close(); unix.close()
                if sleeper.poll() is None: sleeper.terminate()
                sleeper.wait(timeout=3)

    def test_profile_rejects_outside_symlink_and_overlapping_directories(self):
        taskroot=ROOT/'.agent-local/f03-t04';taskroot.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=taskroot) as d:
            root=Path(d);read=root/'read';read.mkdir();scratch=root/'scratch';scratch.mkdir(); link=root/'link';link.symlink_to(read)
            with self.assertRaises(ValueError): profile(JDK,[link],scratch)
            with self.assertRaises(ValueError): profile(JDK,[read],read)
            with self.assertRaises(ValueError): profile(JDK,[ROOT],scratch)
            with self.assertRaises(ValueError): profile(Path('/usr'),[read],scratch)
    def test_ledger_timeout_stops_sandboxed_trusted_child(self):
        import sys,time
        from baseline.budget import GlobalBudget
        from baseline.tests.test_budget import manifest
        from metrics.harness import Ledger,initialize_authority
        taskroot=ROOT/'.agent-local/f03-t04'; taskroot.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=taskroot) as d:
            root=Path(d);inp=root/'input';inp.mkdir();scratch=root/'scratch';scratch.mkdir();classes=inp/'classes';classes.mkdir()
            java=inp/'DelayedCanary.java';java.write_text('import java.nio.file.*; class DelayedCanary { public static void main(String[] a) throws Exception { Thread.sleep(1600); Files.writeString(Path.of(a[0]),"late"); } }\n')
            subprocess.run([str(JDK/'bin/javac'),'-proc:none','--release','21','-d',str(classes),str(java)],check=True,capture_output=True,timeout=30)
            auth=root/'authority';initialize_authority(auth);budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ledger=Ledger(root/'a.sqlite',manifest('access','A'),authority_root=auth);marker=scratch/'late'
            try:
                policy=profile(JDK,[inp],scratch)
                command=['/usr/bin/env','-i','PATH=/usr/bin:/bin','TMPDIR='+str(scratch),'/usr/bin/sandbox-exec','-p',policy,str(JDK/'bin/java'),'-Xint','-Xmx64m','-Duser.home='+str(scratch),'-Djava.io.tmpdir='+str(scratch),'-cp',str(classes),'DelayedCanary',str(marker)]
                result=budget.run(ledger,command,task='access',arm='A',component='trusted_sandbox_canary',timeout=.5)
                self.assertEqual(result['status'],'timeout'); self.assertEqual(result['global_status'],'timeout')
                time.sleep(1.8);self.assertFalse(marker.exists())
                self.assertTrue(ledger.totals()['complete'])
            finally: budget.close();ledger.close()
