"""Trusted bounded OpenRewrite inspection; parses source, never runs it."""
import os
from pathlib import Path
import resource
import subprocess
import sys

if __name__=='__main__':
    if len(sys.argv)!=5: raise SystemExit('java, classpath, source, new output required')
    java,classpath,source,output=sys.argv[1:]
    fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    resource.setrlimit(resource.RLIMIT_FSIZE,(1048576,1048576))
    with os.fdopen(fd,'wb') as out:
        p=subprocess.run([java,'-Xmx512m','-cp',classpath,'LstInspect',source],stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.DEVNULL)
        out.flush(); os.fsync(out.fileno())
    raise SystemExit(p.returncode)
