"""Trusted process wrapper: no shell and no raw guest output returned."""
import os
import selectors
import subprocess
import time
from result import parse_result

LIMIT = 128 * 1024


def run_trusted(launcher, kernel, initrd, nonce, timeout=120, parser=parse_result):
    if not 0 < timeout <= 120:
        raise ValueError('timeout')
    # The caller must verify the launcher and image hashes before calling.
    proc = subprocess.Popen([str(launcher), str(kernel), str(initrd)], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env={'PATH': '/usr/bin:/bin'}, close_fds=True)
    selector = selectors.DefaultSelector()
    selector.register(proc.stdout, selectors.EVENT_READ)
    data = bytearray()
    deadline = time.monotonic() + timeout
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError('timeout')
            if not selector.select(remaining):
                raise ValueError('timeout')
            chunk = os.read(proc.stdout.fileno(), 4096)
            if not chunk:
                if proc.wait(timeout=5) != 0:
                    raise ValueError('guest process failed')
                return parser(bytes(data), nonce)
            data.extend(chunk)
            if len(data) > LIMIT:
                raise ValueError('guest output limit')
    finally:
        selector.close()
        proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
