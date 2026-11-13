"""Task-local macOS generated-Java isolation; trusted same-UID limitations apply."""
import json
import os
from pathlib import Path
import secrets
import selectors
import signal
import subprocess
import time

ROOT=Path(__file__).resolve().parents[2]
TASK=ROOT/'.agent-local/eo68-benchmark'
JDK=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home'


def _quoted(path):return json.dumps(str(Path(path).resolve()))


def profile(reads,writes):
    reads=[Path(x).resolve(strict=True) for x in reads];writes=[Path(x).resolve(strict=True) for x in writes]
    task=TASK.resolve(strict=True)
    if any(not p.is_relative_to(task) or not p.is_dir() for p in reads+writes):raise ValueError('invalid sandbox path')
    if any(a==b or a in b.parents or b in a.parents for a in reads for b in writes):raise ValueError('overlapping read/write')
    clauses=['(version 1)','(deny default)',
      '(allow process-exec (literal '+_quoted(JDK/'bin/java')+') (literal '+_quoted(JDK/'bin/javac')+'))',
      '(allow file-read* (subpath '+_quoted(JDK)+'))',
      '(allow file-read* (subpath "/System/Library") (subpath "/usr/lib") (subpath "/usr/share/icu"))',
      '(allow file-read* (literal "/dev/null") (literal "/dev/random") (literal "/dev/urandom"))',
      '(allow file-write* (literal "/dev/null"))','(allow file-read-data (literal "/"))',
      '(allow sysctl-read (sysctl-name-prefix "hw.") (sysctl-name-prefix "vm."))',
      '(allow mach-lookup (global-name "com.apple.system.logger") (global-name "com.apple.system.opendirectoryd.libinfo"))']
    for p in reads:clauses.append('(allow file-read* (subpath '+_quoted(p)+'))')
    for p in writes:clauses.append('(allow file-read* file-write* (subpath '+_quoted(p)+'))')
    ancestors=set()
    for p in [JDK,ROOT,*reads,*writes]:ancestors.update(p.parents)
    clauses.append('(allow file-read-metadata '+' '.join('(literal '+_quoted(p)+')' for p in sorted(ancestors))+')')
    return '\n'.join(clauses)+'\n'


def run(source,run_dir,*,timeout=25):
    """Compile candidate + trusted test, then execute; never feeds output to a model."""
    root=Path(run_dir).resolve(strict=True)
    if not root.is_relative_to(TASK.resolve(strict=True)):raise ValueError('output outside task')
    inputs=root/'inputs';classes=root/'classes';tmp=root/'tmp'
    for p in (inputs,classes,tmp):p.mkdir()
    (inputs/'kruskal.java').write_bytes(source)
    (inputs/'EdgeOracle.java').write_bytes((ROOT/'experiments/eo68/EdgeOracle.java').read_bytes())
    stub=inputs/'prim';stub.mkdir();(stub/'WeightGraph.java').write_bytes((ROOT/'experiments/eo68/stub/prim/WeightGraph.java').read_bytes())
    empty=inputs/'empty';empty.mkdir();nonce=secrets.token_hex(24);env={'PATH':'/usr/bin:/bin','TMPDIR':str(tmp)}
    base=['-Xint','-Xmx128m','-XX:MaxDirectMemorySize=32m','-XX:+DisableAttachMechanism','-Duser.home='+str(tmp),'-Djava.io.tmpdir='+str(tmp)]
    compile_cmd=['/usr/bin/sandbox-exec','-p',profile([inputs],[classes,tmp]),str(JDK/'bin/javac'),*['-J'+x for x in base],'-proc:none','--release','21','-encoding','UTF-8','-classpath',str(empty),'-d',str(classes),str(inputs/'kruskal.java'),str(inputs/'EdgeOracle.java'),str(stub/'WeightGraph.java')]
    def call(command,limit):
        start=time.monotonic(); output={'stdout':bytearray(),'stderr':bytearray()}
        proc=subprocess.Popen(command,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
        selector=selectors.DefaultSelector()
        for key,stream in (('stdout',proc.stdout),('stderr',proc.stderr)):
            os.set_blocking(stream.fileno(),False);selector.register(stream,selectors.EVENT_READ,key)
        reason=None
        try:
            while selector.get_map():
                remaining=limit-(time.monotonic()-start)
                if remaining<=0:reason='timeout';break
                for event,_ in selector.select(min(remaining,.25)):
                    chunk=os.read(event.fileobj.fileno(),4096)
                    if not chunk:selector.unregister(event.fileobj);continue
                    target=output[event.data]
                    if len(target)+len(chunk)>16384:reason='output_limit';break
                    target.extend(chunk)
                if reason:break
            if reason is None:
                remaining=limit-(time.monotonic()-start)
                if remaining<=0:reason='timeout'
                else:
                    try:proc.wait(timeout=remaining)
                    except subprocess.TimeoutExpired:reason='timeout'
            if reason:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                proc.wait(timeout=5)
        finally:
            selector.close()
            for stream in (proc.stdout,proc.stderr):stream.close()
            if proc.poll() is None:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                proc.wait(timeout=5)
        return {'exit':proc.returncode,'stdout':bytes(output['stdout']),'stderr':bytes(output['stderr']),
                'wall':time.monotonic()-start,'timeout':reason=='timeout','failure':reason}
    compiled=call(compile_cmd,timeout)
    if compiled['exit']!=0:return {'status':'compile_failed','compile':compiled,'run':None}
    execute=['/usr/bin/sandbox-exec','-p',profile([classes],[tmp]),str(JDK/'bin/java'),*base,'-cp',str(classes),'EdgeOracle',nonce]
    result=call(execute,timeout);marker=(nonce+':0\n').encode()
    status='pass' if result['failure'] is None and result['exit']==0 and result['stdout']==marker else 'failed'
    return {'status':status,'compile':compiled,'run':result}
