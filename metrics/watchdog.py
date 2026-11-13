"""Independent child owner. EOF of supervisor control pipe stops the process group."""
import json
import os
import fcntl
import stat
import select
import signal
import subprocess
import sys
import time


def stop_group(group_id, max_wait=1.5):
    """Stop the owned group while its unreaped leader reserves the group ID."""
    def best_effort():
        try:
            os.killpg(group_id, signal.SIGKILL)
        except OSError:
            pass

    end = time.monotonic() + max_wait
    while time.monotonic() < end:
        try:
            # Inspect only numeric identity/group/UID and state; retain only the owned group.
            snapshot = subprocess.run(['ps', '-axo', 'pid=,pgid=,uid=,stat='],
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                      timeout=min(.5, max(.01, end - time.monotonic())), check=True)
            members = []
            for line in snapshot.stdout.splitlines():
                fields = line.split()
                if len(fields) != 4:
                    raise ValueError('invalid snapshot')
                pid, pgid, uid = map(int, fields[:3])
                if pgid == group_id:
                    if uid != os.getuid():
                        # Known foreign membership: never signal the group.
                        return False
                    members.append((pid, fields[3]))
            # The unreaped child reserves the group leader's PID against reuse.
            if not any(pid == group_id for pid, _ in members):
                raise ValueError('owned leader absent from snapshot')
            if all(state.startswith('Z') for _, state in members):
                return True
        except (OSError, ValueError, subprocess.SubprocessError):
            # With no trustworthy snapshot, stop the leased group anyway but never
            # claim verification. An unobserved foreign member could receive the signal.
            best_effort()
            return False
        try:
            os.killpg(group_id, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            # A later snapshot can still prove the group is zombie-only.
            pass
        except OSError:
            return False
        time.sleep(.01)
    return False


def main():
    control = int(sys.argv[1])
    config = json.loads(sys.stdin.readline())
    deadline = config['deadline']
    ready, _, _ = select.select([control], [], [], 0)
    # When both are observed at launch, deadline takes precedence: the task
    # has already exhausted its assigned time, regardless of owner state.
    expired = time.monotonic() >= deadline
    owner_gone = bool(ready and not os.read(control, 1)) if not expired else False
    if expired or owner_gone:
        print(json.dumps({'status': 'timeout' if expired else 'cancelled', 'exit_code': None,
                          'direct_child_cpu_seconds': None,
                          'reason': 'deadline before launch' if expired else 'owner gone before launch',
                          'cleanup': 'not_started', 'child_pid': None}), flush=True)
        os.close(control)
        return
    child = None
    code = cpu = None
    status, reason = 'failed', None
    cleanup = 'not_started'
    try:
        capability_fd=config.get('capability_fd')
        passed=()
        permit_fd=config.get('permit_fd')
        if permit_fd is not None:
            if (type(permit_fd) is not int or permit_fd<3 or permit_fd in (control,capability_fd)
                or not stat.S_ISFIFO(os.fstat(permit_fd).st_mode)
                or fcntl.fcntl(permit_fd,fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY):
                raise ValueError('invalid guard descriptor')
            passed+=(permit_fd,)
        if capability_fd is not None:
            if (type(capability_fd) is not int or capability_fd<3 or capability_fd==control
                or not stat.S_ISFIFO(os.fstat(capability_fd).st_mode)
                or fcntl.fcntl(capability_fd,fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY):
                raise ValueError('invalid capability descriptor')
            passed+=(capability_fd,)
        child = subprocess.Popen(config['command'], start_new_session=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, pass_fds=passed, env=config.get('env'))
        while True:
            # WNOWAIT keeps the group leader's PID reserved until killpg has been issued.
            info = os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if info is not None:
                status = 'completed' if info.si_code == os.CLD_EXITED and info.si_status == 0 else 'failed'
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                status, reason = 'timeout', 'deadline'
                break
            ready, _, _ = select.select([control], [], [], min(.01, remaining))
            if ready and not os.read(control, 1):
                status, reason = 'cancelled', 'supervisor control closed'
                break
    except BaseException as e:
        reason = type(e).__name__
        status = 'interrupted'
    finally:
        if child is not None:
            confirmed = stop_group(child.pid)
            cleanup = 'confirmed' if confirmed else 'unconfirmed'
            if not confirmed:
                status, reason = 'interrupted', 'process group cleanup unconfirmed'
            try:
                pid, ws, usage = os.wait4(child.pid, 0 if confirmed else os.WNOHANG)
                if pid:
                    code = os.waitstatus_to_exitcode(ws)
                    child.returncode = code
                    cpu = usage.ru_utime + usage.ru_stime
            except ChildProcessError:
                status, reason, cleanup = 'interrupted', 'child accounting unavailable', 'unconfirmed'
        os.close(control)
    try:
        print(json.dumps({'status': status, 'exit_code': code, 'direct_child_cpu_seconds': cpu, 'reason': reason, 'cleanup': cleanup, 'child_pid': child.pid if child is not None else None}), flush=True)
    except BrokenPipeError:
        pass


if __name__ == '__main__':
    main()
