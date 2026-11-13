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
    denied("input_write", () -> Files.writeString(Path.of(a[1]),"bad"));
    denied("tcp", () -> {try(Socket s=new Socket()){ s.connect(new InetSocketAddress("127.0.0.1",Integer.parseInt(a[2])),500); }});
    denied("unix", () -> {try(SocketChannel s=SocketChannel.open(StandardProtocolFamily.UNIX)){s.connect(UnixDomainSocketAddress.of(a[3]));}});
    denied("spawn", () -> new ProcessBuilder(a[4],"-version").start().waitFor());
    Files.writeString(Path.of(a[5]),"ok"); System.out.println("scratch:OK");
  }
}
'''

class SandboxTest(unittest.TestCase):
    def test_task_owned_canaries(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d:
            p=Path(d); inp=p/'input'; inp.mkdir(); scratch=p/'scratch'; scratch.mkdir(); out=p/'outside'; out.mkdir()
            secret=out/'canary'; secret.write_text('harmless'); target=inp/'immutable'; target.write_text('unchanged'); link=inp/'link'; link.symlink_to(secret)
            source=p/'Canary.java'; source.write_text(JAVA); classes=inp/'classes'; classes.mkdir()
            subprocess.run([str(JDK/'bin/javac'),'-proc:none','--release','21','-d',str(classes),str(source)],check=True,capture_output=True,timeout=30)
            tcp=socket.socket(); tcp.bind(('127.0.0.1',0)); tcp.listen()
            unix=socket.socket(socket.AF_UNIX); unixpath=str(out/'local.sock'); unix.bind(unixpath); unix.listen()
            try:
                policy=profile(JDK,[inp],scratch)
                cmd=['/usr/bin/sandbox-exec','-p',policy,str(JDK/'bin/java'),'-Xmx64m','-Duser.home='+str(scratch),'-Djava.io.tmpdir='+str(scratch),'-cp',str(classes),'Canary',str(secret),str(target),str(tcp.getsockname()[1]),unixpath,str(JDK/'bin/java'),str(scratch/'result'),str(link),str(os.getpid())]
                r=subprocess.run(cmd,capture_output=True,text=True,timeout=20,env={'PATH':'/usr/bin:/bin','TMPDIR':str(scratch)})
                self.assertEqual(r.returncode,0,r.stderr+"\n"+r.stdout)
                self.assertEqual(set(r.stdout.splitlines()),{'outside_read:DENIED','symlink_read:DENIED','process_info:DENIED','input_write:DENIED','tcp:DENIED','unix:DENIED','spawn:DENIED','scratch:OK'})
                self.assertEqual(target.read_text(),'unchanged')
            finally: tcp.close(); unix.close()
