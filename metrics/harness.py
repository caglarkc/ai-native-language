"""F03-T03 CPU-only supervisor. The ledger is the budget authority, not the child."""
import contextlib
import fcntl
import json
import os
import signal
import sqlite3
import subprocess
import time
from pathlib import Path

LIMITS = {'wall_seconds': 1800.0, 'gpu_seconds': 600.0, 'tools': 100, 'repairs': 3, 'retries': 2}
ROLES = {'input', 'output', 'forced', 'draft'}


def validate_manifest(m):
    required = ('schema_version', 'run_id', 'task_id', 'arm', 'protocol', 'repository', 'dataset',
                'core_bundle', 'model_bundle', 'event_version', 'codebook', 'compiler', 'runtime',
                'host', 'precision', 'batching', 'cache', 'seed', 'oracle')
    if not isinstance(m, dict) or any(k not in m for k in required):
        raise ValueError('manifest is missing required fields; unknown values must be explicit null')
    if m['schema_version'] != '1.0' or m['arm'] not in {'A', 'B', 'C', 'D', 'E'}:
        raise ValueError('invalid schema or arm')
    if not all(isinstance(m[k], str) and m[k] for k in ('run_id', 'task_id', 'protocol')):
        raise ValueError('run, task and protocol must be identified')


def event_counts(events):
    counts = {role: 0 for role in ROLES}
    for i, event in enumerate(events):
        if event.get('eventVersion') != '0.1' or event.get('position') != i or event.get('role') not in ROLES:
            raise ValueError('invalid event version, position or role')
        counts[event['role']] += 1
    return counts


class Ledger:
    def __init__(self, path, manifest, limits=None):
        validate_manifest(manifest)
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = open(str(self.path) + '.lock', 'a+b')
        self.db = sqlite3.connect(self.path, timeout=0, isolation_level=None)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, component TEXT NOT NULL,
          started_utc TEXT NOT NULL, ended_utc TEXT, wall REAL, status TEXT NOT NULL, exit_code INTEGER,
          direct_child_cpu REAL, reason TEXT, reported TEXT, gpu_allocated_wall REAL, gpu_declared INTEGER NOT NULL);''')
        self.limits = dict(LIMITS)
        if limits:
            for k, v in limits.items():
                if k not in LIMITS or isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v <= LIMITS[k]:
                    raise ValueError('limits may only be lowered')
                self.limits[k] = v
        with self.exclusive():
            m = json.dumps(manifest, sort_keys=True, separators=(',', ':'))
            for k, v in [('manifest', m), ('limits', json.dumps(self.limits, sort_keys=True))]:
                old = self.db.execute('SELECT value FROM meta WHERE key=?', (k,)).fetchone()
                if old and old[0] != v:
                    raise ValueError('ledger identity or limits changed')
                self.db.execute('INSERT OR IGNORE INTO meta VALUES (?, ?)', (k, v))
            self.db.execute("INSERT OR IGNORE INTO meta VALUES ('monotonic_start', ?)", (str(time.monotonic()),))
            self.db.execute("INSERT OR IGNORE INTO meta VALUES ('boot_epoch', ?)", (str(time.time() - time.monotonic()),))
            # A previously running supervisor may have died before it could reap children.
            self.db.execute("UPDATE attempts SET status='interrupted', reason='supervisor lost; cost unknown' WHERE status='running'")

    @contextlib.contextmanager
    def exclusive(self):
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            self.db.close()
            self.lock.close()
            raise RuntimeError('ledger already in use') from e
        try:
            yield
        finally:
            fcntl.flock(self.lock, fcntl.LOCK_UN)

    def close(self):
        self.db.close()
        self.lock.close()

    def elapsed(self):
        start = float(self.db.execute("SELECT value FROM meta WHERE key='monotonic_start'").fetchone()[0])
        boot = float(self.db.execute("SELECT value FROM meta WHERE key='boot_epoch'").fetchone()[0])
        now = time.monotonic()
        if now < start or abs((time.time() - now) - boot) > 2:
            raise RuntimeError('clock continuity uncertain; budget unavailable')
        return now - start

    def finalize(self):
        with self.exclusive():
            if not self.totals()['complete']:
                raise RuntimeError('interrupted ledger cannot be finalized as measured')
            elapsed = self.elapsed()
            self.db.execute("INSERT INTO meta VALUES ('final_wall_seconds', ?)", (str(elapsed),))
            return elapsed

    def totals(self):
        rows = self.db.execute('SELECT kind, wall, status, gpu_allocated_wall, gpu_declared FROM attempts').fetchall()
        final = self.db.execute("SELECT value FROM meta WHERE key='final_wall_seconds'").fetchone()
        return {'wall_seconds': float(final[0]) if final else self.elapsed(),
                'attempt_wall_seconds': sum(r[1] or 0 for r in rows), 'gpu_allocated_wall_upper_seconds': sum(r[3] or 0 for r in rows), 'finalized': bool(final), 'tools': len(rows),
                'repairs': sum(r[0] == 'repair' for r in rows),
                'retries': sum(r[0] == 'transient_retry' for r in rows),
                'complete': all(r[1] is not None and (not r[4] or r[3] is not None) for r in rows)}

    def run(self, command, *, kind='initial', component='tool', gpu=False, timeout=None, reported=None):
        if not isinstance(gpu, bool):
            raise ValueError('gpu must be boolean')
        if kind not in {'initial', 'tool', 'repair', 'transient_retry', 'fallback'} or not component:
            raise ValueError('invalid kind or component')
        if kind == 'transient_retry' and (not reported or not reported.get('transient_reason')):
            raise ValueError('transient retry requires reason')
        if not command or not all(isinstance(x, str) for x in command):
            raise ValueError('command must be an argument list')
        with self.exclusive():
            totals = self.totals()
            if totals['finalized']:
                raise RuntimeError('ledger is finalized')
            if not totals['complete']:
                raise RuntimeError('interrupted ledger has unknown cost; no restart allowed')
            if totals['tools'] >= self.limits['tools'] or (kind == 'repair' and totals['repairs'] >= self.limits['repairs']) or (kind == 'transient_retry' and totals['retries'] >= self.limits['retries']):
                raise RuntimeError('shared budget exhausted')
            remaining = self.limits['wall_seconds'] - totals['wall_seconds']
            if timeout is not None and timeout <= 0:
                raise ValueError('timeout must be positive')
            # Reserve a small shutdown margin; scheduler pauses can still overshoot.
            gpu_remaining = self.limits['gpu_seconds'] - totals['gpu_allocated_wall_upper_seconds'] if gpu else remaining
            deadline = min(remaining - .1, gpu_remaining - .1 if gpu else remaining, timeout if timeout is not None else remaining)
            if deadline <= 0:
                raise RuntimeError('wall budget exhausted')
            start = time.monotonic()
            now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            cur = self.db.execute("INSERT INTO attempts(kind,component,started_utc,status,reported,gpu_declared) VALUES (?,?,?,'running',?,?)", (kind, component, now, json.dumps(reported) if reported is not None else None, int(gpu)))
            aid = cur.lastrowid
            child = None
            status, code, cpu, reason = 'failed', None, None, None
            cancelled = False
            old_handlers = {}
            def cancel(signum, frame):
                nonlocal cancelled
                cancelled = True
            try:
                for sig in (signal.SIGTERM, signal.SIGINT):
                    old_handlers[sig] = signal.signal(sig, cancel)
                child = subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                while True:
                    pid, wait_status, usage = os.wait4(child.pid, os.WNOHANG)
                    if pid:
                        code = os.waitstatus_to_exitcode(wait_status)
                        child.returncode = code
                        cpu = usage.ru_utime + usage.ru_stime
                        status = 'completed' if code == 0 else 'failed'
                        break
                    if cancelled or time.monotonic() - start >= deadline:
                        status = 'cancelled' if cancelled else 'timeout'
                        reason = 'signal' if cancelled else 'deadline'
                        break
                    time.sleep(min(0.01, max(0, deadline - (time.monotonic() - start))))
            except BaseException as e:
                reason = type(e).__name__
                status = 'failed'
            finally:
                if child:
                    # Kill the entire group even after normal exit: descendants cannot outlive the attempt.
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    if code is None:
                        try:
                            _, ws, usage = os.wait4(child.pid, 0)
                            code = os.waitstatus_to_exitcode(ws)
                            child.returncode = code
                            cpu = usage.ru_utime + usage.ru_stime
                        except ChildProcessError:
                            pass
                for sig, handler in old_handlers.items():
                    signal.signal(sig, handler)
                wall = time.monotonic() - start
                self.db.execute('UPDATE attempts SET ended_utc=?, wall=?, status=?, exit_code=?, direct_child_cpu=?, reason=?, gpu_allocated_wall=? WHERE id=?',
                                (time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), wall, status, code, cpu, reason, wall if gpu else None, aid))
            return {'id': aid, 'status': status, 'exit_code': code, 'wall_seconds': wall, 'direct_child_cpu_seconds': cpu,
                    'tree_cpu_seconds': None, 'gpu_kernel_seconds': None, 'gpu_allocated_wall_upper_seconds': wall if gpu else None}


def summarize(tasks):
    """One record per assigned task; independent oracle references required for accepted tasks."""
    arms = {}
    seen = set()
    for t in tasks:
        arm, task = t['arm'], t['task_id']
        if arm not in {'A', 'B', 'C', 'D', 'E'} or (arm, task) in seen:
            raise ValueError('invalid arm or duplicate assignment')
        seen.add((arm, task))
        if t['outcome'] not in {'completed', 'failed', 'timeout', 'cancelled', 'interrupted'}:
            raise ValueError('invalid outcome')
        accepted = t['accepted']
        if not isinstance(accepted, bool) or (accepted and (t['outcome'] != 'completed' or not t.get('oracle_ref'))):
            raise ValueError('accepted task requires completed independent oracle reference')
        success = accepted and (arm in 'AB' or (t.get('pure_p') is True and not t.get('fallback_used', False)))
        arms.setdefault(arm, []).append((t, success))
    result = {}
    for arm, records in arms.items():
        n = len(records)
        successes = sum(s for _, s in records)
        times = [t.get('wall_seconds') for t, _ in records]
        complete = all(isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 for x in times)
        closed_tasks = [t for t, _ in records if t['outcome'] == 'completed']
        closed = sorted(t['wall_seconds'] for t in closed_tasks if isinstance(t.get('wall_seconds'), (int, float)) and not isinstance(t['wall_seconds'], bool) and t['wall_seconds'] >= 0)
        closed_complete = len(closed) == len(closed_tasks)
        import math
        result[arm] = {'assigned': n, 'successes': successes, 'success_fraction': successes / n,
                       'timeout_fraction': sum(t['outcome'] == 'timeout' for t, _ in records) / n,
                       'all_wall_seconds': sum(times) if complete else None,
                       'wall_seconds_per_success': sum(times) / successes if complete and successes else None,
                       'completed_p95_seconds': closed[math.ceil(.95 * len(closed)) - 1] if closed and closed_complete else None,
                       'cost_status': 'reported' if complete else 'inconclusive',
                       'gpu_seconds_per_success': None, 'gpu_status': 'not_measured'}
    return result
