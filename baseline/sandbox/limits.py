"""Guarded sandbox process observer; RSS threshold is sampled, not a hard cap.

The caller must run under the outer Ledger watchdog. This function is not a
security boundary for the same UID and cannot stop memory bursts between polls.
"""
import os
from pathlib import Path
import selectors
import subprocess
import time
from baseline.sandbox.profile import JDK,ROOT,profile


def observe(program,args,readable,scratch,*,timeout,rss_limit_bytes,output_limit_bytes=16384):
    from baseline.sandbox.guard import require_ready
    require_ready()
    if program not in ('java','javac') or not isinstance(args,list) or not all(isinstance(x,str) for x in args): raise ValueError('invalid executable')
    if any(x.startswith(('-X','-XX','-D','-J','-agent','-javaagent','-proc:','@')) for x in args): raise ValueError('JVM and processor options are fixed')
    if type(timeout) not in (int,float) or not 0<timeout<=30 or type(rss_limit_bytes) is not int or not 32*1024**2<=rss_limit_bytes<=512*1024**2 or type(output_limit_bytes) is not int or not 1<=output_limit_bytes<=16384:
        raise ValueError('invalid observer limits')
    scratch=Path(scratch);policy=profile(JDK,readable,scratch)
    flags=['-Xint','-Xmx128m','-XX:MaxDirectMemorySize=32m','-XX:+DisableAttachMechanism',
           '-Duser.home='+str(scratch),'-Djava.io.tmpdir='+str(scratch)]
    if program=='javac': flags=['-J'+x for x in flags]+['-proc:none']
    cmd=['/usr/bin/sandbox-exec','-p',policy,str(JDK/'bin'/program),*flags,*args]
    p=subprocess.Popen(cmd,cwd=ROOT,env={'PATH':'/usr/bin:/bin','TMPDIR':str(scratch)},stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,close_fds=True)
    sel=selectors.DefaultSelector();started=time.monotonic();next_sample=started;peak=0;samples=0;reason=None;exited_at=None
    chunks={'stdout':bytearray(),'stderr':bytearray()}
    try:
        for label,stream in (('stdout',p.stdout),('stderr',p.stderr)):
            os.set_blocking(stream.fileno(),False);sel.register(stream,selectors.EVENT_READ,label)
        while p.poll() is None or sel.get_map():
            now=time.monotonic()
            if p.poll() is not None:
                if exited_at is None: exited_at=now
                if sel.get_map() and now-exited_at>.5:
                    reason='interrupted';break
            if p.poll() is None and now-started>=timeout:
                reason='timeout';p.kill()
            if p.poll() is None and now>=next_sample:
                try:
                    r=subprocess.run(['/bin/ps','-o','rss=','-p',str(p.pid)],capture_output=True,text=True,timeout=.5,env={'PATH':'/usr/bin:/bin'})
                    text=r.stdout.strip()
                    if r.returncode!=0 or not text.isascii() or not text.isdigit(): raise ValueError('RSS unavailable')
                    rss=int(text)*1024;peak=max(peak,rss);samples+=1
                    if rss>=rss_limit_bytes: reason='rss_limit';p.kill()
                except (OSError,ValueError,subprocess.SubprocessError):
                    if p.poll() is None:
                        reason='interrupted'
                        try:p.kill()
                        except ProcessLookupError:pass
                next_sample=time.monotonic()+.02
            for key,_ in sel.select(.01):
                try: data=os.read(key.fileobj.fileno(),4096)
                except BlockingIOError: continue
                if not data: sel.unregister(key.fileobj);key.fileobj.close();continue
                out=chunks[key.data]
                if len(out)+len(data)>output_limit_bytes:
                    out.extend(data[:max(0,output_limit_bytes-len(out))]);reason='output_limit'
                    if p.poll() is None:p.kill()
                else: out.extend(data)
        code=p.wait(timeout=1)
        if reason is None and samples==0: reason='interrupted'
        status=reason or ('completed' if code==0 else 'failed')
        return {'status':status,'exit_code':code,'stdout':bytes(chunks['stdout']),'stderr':bytes(chunks['stderr']),
                'peak_direct_child_rss_bytes':peak if samples else None,'rss_samples':samples,
                'rss_sampling_interval_seconds':.02,'rss_limit_bytes':rss_limit_bytes,
                'jvm_heap_limit_bytes':128*1024**2,'direct_buffer_limit_bytes':32*1024**2,
                'native_memory_hard_limit':None,
                'wall_seconds':time.monotonic()-started}
    finally:
        sel.close()
        for stream in (p.stdout,p.stderr):
            if stream and not stream.closed: stream.close()
        if p.poll() is None:
            p.kill();p.wait(timeout=2)
