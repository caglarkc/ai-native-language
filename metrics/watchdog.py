"""Independent child owner. EOF of supervisor control pipe stops the process group."""
import json
import os
import select
import signal
import subprocess
import sys
import time


def stop_group(group_id, max_wait=1.5):
    """Confirm only zombies remain, keeping the leader PID reserved through inspection."""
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
                    return False
                pid, pgid, uid = map(int, fields[:3])
                if pgid == group_id:
                    if uid != os.getuid():
                        return False
                    members.append((pid, fields[3]))
            # The unreaped child reserves the group leader's PID against reuse.
            if not any(pid == group_id for pid, _ in members):
                return False
            if all(state.startswith('Z') for _, state in members):
                return True
            os.killpg(group_id, signal.SIGKILL)
        except ProcessLookupError:
            # Recheck the snapshot, including the still-reserved leader.
            pass
        except PermissionError:
            # A later snapshot may prove the group is zombie-only.
            pass
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
        time.sleep(.01)
    return False


def main():
    control = int(sys.argv[1])
    config = json.loads(sys.stdin.readline())
    deadline = config['deadline']
    ready, _, _ = select.select([control], [], [], 0)
    if time.monotonic() >= deadline or (ready and not os.read(control, 1)):
        print(json.dumps({'status': 'cancelled', 'exit_code': None, 'direct_child_cpu_seconds': None, 'reason': 'owner gone or deadline elapsed before launch', 'cleanup': 'not_started'}), flush=True)
        os.close(control)
        return
    child = None
    code = cpu = None
    status, reason = 'failed', None
    cleanup = 'not_started'
    try:
        child = subprocess.Popen(config['command'], start_new_session=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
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
        print(json.dumps({'status': status, 'exit_code': code, 'direct_child_cpu_seconds': cpu, 'reason': reason, 'cleanup': cleanup}), flush=True)
    except BrokenPipeError:
        pass


if __name__ == '__main__':
    main()
