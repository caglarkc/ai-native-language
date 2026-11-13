"""Guarded sandbox process observer; RSS threshold is sampled, not a hard cap.

The caller must run under the outer Ledger watchdog. This function is not a
security boundary for the same UID and cannot stop memory bursts between polls.
"""
import os
import re
import stat
from pathlib import Path
import selectors
import subprocess
import time
from baseline.sandbox.profile import JDK,ROOT,profile
from baseline.inputs import FILES


def _canonical_path(raw,roots,*,directory):
    if not isinstance(raw,str) or ':' in raw: raise ValueError('invalid classpath or source path')
    p=Path(raw)
    if not p.is_absolute() or p.is_symlink(): raise ValueError('path must be absolute and not a symlink')
    try: resolved=p.resolve(strict=True)
    except OSError as e: raise ValueError('path does not exist') from e
    if p!=resolved or not any(resolved.is_relative_to(root) for root in roots): raise ValueError('path outside allowed directories')
    st=p.stat(follow_symlinks=False)
    if directory:
        if not stat.S_ISDIR(st.st_mode): raise ValueError('directory required')
    elif not stat.S_ISREG(st.st_mode) or st.st_nlink!=1: raise ValueError('regular unlinked source required')
    return p


def _command_schema(program,args,readable,scratch,task):
    if task not in (*FILES,'canary') or not isinstance(args,list) or not all(isinstance(x,str) and len(x.encode('utf-8'))<=4096 for x in args):
        raise ValueError('invalid command schema')
    roots=[Path(x).resolve() for x in readable]; scratch=Path(scratch).resolve()
    if program=='java':
        if len(args)<3 or args[0]!='-cp': raise ValueError('invalid Java command schema')
        _canonical_path(args[1],[*roots,scratch],directory=True)
        main=args[2];app=args[3:]
        if task=='canary':
            if main=='AssertionCanary':
                if app: raise ValueError('assertion canary takes no arguments')
            elif main=='LimitCanary':
                if len(app)!=2 or app[0] not in ('sleep','ram','flood'): raise ValueError('invalid limit canary')
                marker=Path(app[1])
                if not marker.is_absolute() or marker.parent.resolve()!=scratch or marker.is_symlink() or marker.exists(): raise ValueError('invalid canary marker')
            else: raise ValueError('unsupported canary main class')
        else:
            if main=='VisibleTest':
                if app: raise ValueError('visible test takes no arguments')
            elif main=='Launcher':
                if len(app)!=2 or not re.fullmatch(r'[0-9a-f]{48}',app[0]) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',app[1]): raise ValueError('invalid oracle launcher arguments')
            else: raise ValueError('unsupported main class')
        return
    if program!='javac' or len(args)<7 or args[:3]!=['--release','21','-classpath'] or args[4]!='-d': raise ValueError('invalid javac command schema')
    cp=_canonical_path(args[3],[scratch],directory=True)
    if any(cp.iterdir()): raise ValueError('javac classpath must be empty')
    _canonical_path(args[5],[scratch],directory=True)
    sources=[_canonical_path(x,roots,directory=False) for x in args[6:]]
    names=[x.name for x in sources]
    if len(names)!=len(set(names)): raise ValueError('duplicate Java source')
    if task=='canary':
        valid=bool(names) and set(names).issubset({'LimitCanary.java','AssertionCanary.java'})
    else:
        valid=set(names) in (set(FILES[task])|{'VisibleTest.java'},set(FILES[task])|{'Probe.java','Launcher.java'})
    if not valid: raise ValueError('unexpected Java source set')


def observe(program,args,readable,scratch,*,timeout,rss_limit_bytes,output_limit_bytes=16384,task=None):
    from baseline.sandbox.guard import require_ready
    require_ready()
    if program not in ('java','javac') or not isinstance(args,list) or not all(isinstance(x,str) for x in args): raise ValueError('invalid executable')
    if type(timeout) not in (int,float) or not 0<timeout<=30 or type(rss_limit_bytes) is not int or not 32*1024**2<=rss_limit_bytes<=512*1024**2 or type(output_limit_bytes) is not int or not 1<=output_limit_bytes<=16384:
        raise ValueError('invalid observer limits')
    scratch=Path(scratch);policy=profile(JDK,readable,scratch)
    _command_schema(program,args,readable,scratch,task)
    flags=['-da','-Xint','-Xmx128m','-XX:MaxDirectMemorySize=32m','-XX:+DisableAttachMechanism',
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
        return {'status':status,'exit_code':code,'child_pid':p.pid,'stdout':bytes(chunks['stdout']),'stderr':bytes(chunks['stderr']),
                'peak_direct_child_rss_bytes':peak if samples else None,'rss_samples':samples,
                'rss_sampling_interval_seconds':.02,'rss_limit_bytes':rss_limit_bytes,
                'assertions':'disabled','jvm_heap_limit_bytes':128*1024**2,'direct_buffer_limit_bytes':32*1024**2,
                'native_memory_hard_limit':None,
                'wall_seconds':time.monotonic()-started}
    finally:
        sel.close()
        for stream in (p.stdout,p.stderr):
            if stream and not stream.closed: stream.close()
        if p.poll() is None:
            p.kill();p.wait(timeout=2)
