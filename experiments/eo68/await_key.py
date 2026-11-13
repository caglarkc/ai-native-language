"""Single-use FIFO credential handoff; no secret is written to files or stdout."""
import os
from pathlib import Path
import secrets
import stat
from experiments.eo68 import runner

def main():
    parent=runner.TASK.resolve(strict=True)
    channel=parent/('channel-'+secrets.token_hex(12));channel.mkdir(mode=0o700)
    pipe=channel/'credential';os.mkfifo(pipe,0o600)
    try:
        before=pipe.lstat()
        if not stat.S_ISFIFO(before.st_mode) or before.st_uid!=os.getuid() or stat.S_IMODE(before.st_mode)!=0o600:raise RuntimeError('invalid FIFO')
        print('READY '+str(pipe),flush=True)
        fd=os.open(pipe,os.O_RDONLY|os.O_NOFOLLOW)
        try:
            after=os.fstat(fd)
            if (before.st_dev,before.st_ino)!=(after.st_dev,after.st_ino):raise RuntimeError('FIFO replaced')
            value=b''
            while b'\n' not in value and len(value)<=8192:
                chunk=os.read(fd,1024)
                if not chunk:break
                value+=chunk
        finally:os.close(fd)
        key=value.rstrip(b'\r\n').decode('utf-8');value=b''
        if not key or '\n' in key or '\r' in key or len(key)>8192:raise RuntimeError('invalid credential')
        runner.execute(key)
        key=''
    finally:
        if pipe.exists() and pipe.is_fifo():pipe.unlink()
        channel.rmdir()

if __name__=='__main__':
    try:main()
    except Exception:print('RUNNER_FAILED',flush=True)
