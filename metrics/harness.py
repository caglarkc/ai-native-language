"""F03-T03 CPU-only supervisor. The ledger is the budget authority, not the child."""
import contextlib
import fcntl
import math
import json
import os
import signal
import sqlite3
import secrets
import stat
import subprocess
import time
import sys
from pathlib import Path

LIMITS = {'wall_seconds': 1800.0, 'gpu_seconds': 600.0, 'tools': 100, 'repairs': 3, 'retries': 2}
ROLES = {'input', 'output', 'forced', 'draft'}


class LedgerLimitNotStarted(RuntimeError):
    """A ledger limit rejected this attempt before an attempt or child was created."""


def _capability_command_allowed(command,kind,component,gpu,fd):
    sandbox = (kind=='tool' and component in ('visible_test','oracle') and len(command)==7
               and command[:3]==[sys.executable,'-m','baseline.sandbox.check_worker'])
    remote = (kind in ('initial','repair','transient_retry') and component=='remote_model' and len(command) in (9,10)
              and command[:3]==[sys.executable,'-m','baseline.remote_worker'])
    return not gpu and ((sandbox and command[-1]==str(fd)) or (remote and command[8]==str(fd)))


def validate_capability_fd(command,kind,component,gpu,fd):
    """Only a read-only pipe for an explicitly scoped worker may be inherited."""
    if fd is None:return
    if type(fd) is not int or fd<3 or not _capability_command_allowed(command,kind,component,gpu,fd):
        raise ValueError('invalid capability descriptor scope')
    try:
        mode=os.fstat(fd).st_mode;flags=fcntl.fcntl(fd,fcntl.F_GETFL)
    except OSError as e:raise ValueError('invalid capability descriptor') from e
    if not stat.S_ISFIFO(mode) or flags & os.O_ACCMODE != os.O_RDONLY:
        raise ValueError('capability descriptor must be a read-only pipe')


def validate_permit_fd(command,kind,component,gpu,fd,key_fd):
    """Dedicated guard pipe for only the fixed workers, never the secret pipe."""
    if fd is None:return
    if type(fd) is not int or fd<3 or fd==key_fd or not isinstance(command,list):
        raise ValueError('invalid guard descriptor')
    remote=(kind in ('initial','repair','transient_retry') and component=='remote_model' and len(command)==10
            and command[:3]==[sys.executable,'-m','baseline.remote_worker'] and command[-2:]==[str(key_fd),str(fd)])
    sandbox=(kind=='tool' and component in ('visible_test','oracle') and len(command)==10 and key_fd is None
             and command[:3]==[sys.executable,'-m','baseline.sandbox.check_worker'] and command[-4] in ('A','B')
             and command[-3]==component and command[-2] in ('remote','runtime') and command[-1]==str(fd))
    local=(gpu and kind in ('initial','repair') and component=='model' and key_fd is None and len(command) in (9,10)
           and command[0]==str(Path(__file__).resolve().parents[1]/'.agent-local/f01-t03/venv/bin/python')
           and command[1:5]==['-I','-S','-B',str(Path(__file__).resolve().parents[1]/'baseline/local_bootstrap.py')] and command[6] in ('access','price','planner','names')
           and command[7] in ('A','B') and command[8]==str(fd)
           and (len(command)==9 or (len(command[9])==64 and all(c in '0123456789abcdef' for c in command[9]))))
    if not ((not gpu and (remote or sandbox)) or local):raise ValueError('guard descriptor scope mismatch')
    try: mode=os.fstat(fd).st_mode;flags=fcntl.fcntl(fd,fcntl.F_GETFL)
    except OSError as exc:raise ValueError('invalid guard descriptor') from exc
    if not stat.S_ISFIFO(mode) or flags&os.O_ACCMODE!=os.O_RDONLY:raise ValueError('guard descriptor must be read-only pipe')

DEFAULT_AUTHORITY = Path(__file__).resolve().parents[1] / '.agent-local/f03-metrics-authority'


def initialize_authority(authority_root=None):
    """Explicitly create a new trusted namespace; never repairs an existing one."""
    authority = Path(authority_root).resolve() if authority_root else DEFAULT_AUTHORITY
    authority.mkdir(parents=True, exist_ok=False)
    token = secrets.token_hex(32)
    marker = authority / 'authority-id'
    with marker.open('x', encoding='ascii') as f:
        f.write(token + '\n')
        f.flush()
        os.fsync(f.fileno())
    registry = sqlite3.connect(authority / 'registry.sqlite', isolation_level=None)
    try:
        registry.execute('PRAGMA synchronous=FULL')
        registry.executescript("""BEGIN IMMEDIATE;
          CREATE TABLE authority (id TEXT NOT NULL);
          CREATE TABLE bindings (identity TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, token TEXT NOT NULL);
          COMMIT;""")
        registry.execute('INSERT INTO authority VALUES (?)', (token,))
    finally:
        registry.close()
    # Flush the namespace directory after both files exist.
    fd = os.open(authority, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return authority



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
    def __init__(self, path, manifest, limits=None, *, authority_root=None):
        validate_manifest(manifest)
        self.path = Path(path).resolve()
        # The stable authority binds an experiment identity to exactly one ledger path.
        authority = Path(authority_root).resolve() if authority_root else DEFAULT_AUTHORITY
        marker = authority / 'authority-id'
        registry_path = authority / 'registry.sqlite'
        if not marker.is_file() or not registry_path.is_file():
            raise RuntimeError('authority missing or incomplete; explicit bootstrap required for a new namespace')
        try:
            authority_id = marker.read_text(encoding='ascii').strip()
            registry = sqlite3.connect(registry_path.as_uri() + '?mode=rw', uri=True, timeout=30, isolation_level=None)
        except (OSError, sqlite3.Error, UnicodeError) as e:
            raise RuntimeError('authority unavailable') from e
        try:
            registry.execute('PRAGMA synchronous=FULL')
            rows = registry.execute('SELECT id FROM authority').fetchall()
            if len(rows) != 1 or rows[0][0] != authority_id or len(authority_id) != 64:
                raise RuntimeError('authority identity mismatch or incomplete registry')
            identity = json.dumps([manifest['run_id'], manifest['task_id'], manifest['arm']], separators=(',', ':'))
            registry.execute('BEGIN IMMEDIATE')
            previous = registry.execute('SELECT path, token FROM bindings WHERE identity=?', (identity,)).fetchone()
            if previous and (previous[0] != str(self.path) or not self.path.is_file()):
                raise RuntimeError('identity already bound or ledger missing; budget cannot reset')
            token = previous[1] if previous else secrets.token_hex(32)
            registry.execute('INSERT OR IGNORE INTO bindings VALUES (?, ?, ?)', (identity, str(self.path), token))
            bound = registry.execute('SELECT path FROM bindings WHERE identity=?', (identity,)).fetchone()
            if not bound or bound[0] != str(self.path):
                raise RuntimeError('ledger path already bound')
            registry.execute('COMMIT')
        except BaseException:
            if registry.in_transaction:
                registry.execute('ROLLBACK')
            raise
        finally:
            registry.close()
        self.authority = authority
        self.authority_id = authority_id
        self.identity = identity
        self.authority_token = token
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
        try:
            with self.exclusive():
                token_row = self.db.execute("SELECT value FROM meta WHERE key='authority_token'").fetchone()
                if previous and (not token_row or token_row[0] != token):
                    raise RuntimeError('registered ledger missing authority token; budget cannot reset')
                self.db.execute("INSERT OR IGNORE INTO meta VALUES ('authority_token', ?)", (token,))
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

        except BaseException:
            self.close()
            raise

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

    def verify_authority(self):
        marker = self.authority / 'authority-id'
        path = self.authority / 'registry.sqlite'
        if not marker.is_file() or not path.is_file():
            raise RuntimeError('authority missing; budget unavailable')
        registry = None
        try:
            if marker.read_text(encoding='ascii').strip() != self.authority_id:
                raise RuntimeError('authority identity changed')
            registry = sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=30)
            ids = registry.execute('SELECT id FROM authority').fetchall()
            binding = registry.execute('SELECT path, token FROM bindings WHERE identity=?', (self.identity,)).fetchone()
            if ids != [(self.authority_id,)] or binding != (str(self.path), self.authority_token):
                raise RuntimeError('authority binding missing or changed')
        except (OSError, sqlite3.Error, UnicodeError) as e:
            raise RuntimeError('authority unavailable or corrupt') from e
        finally:
            if registry is not None:
                registry.close()

    def elapsed(self):
        start = float(self.db.execute("SELECT value FROM meta WHERE key='monotonic_start'").fetchone()[0])
        boot = float(self.db.execute("SELECT value FROM meta WHERE key='boot_epoch'").fetchone()[0])
        now = time.monotonic()
        if now < start or abs((time.time() - now) - boot) > 2:
            raise RuntimeError('clock continuity uncertain; budget unavailable')
        return now - start

    def finalize(self):
        with self.exclusive():
            self.verify_authority()
            if not self.totals()['complete']:
                raise RuntimeError('interrupted ledger cannot be finalized as measured')
            elapsed = self.elapsed()
            self.db.execute("INSERT INTO meta VALUES ('final_wall_seconds', ?)", (str(elapsed),))
            return elapsed

    def totals(self):
        rows = self.db.execute('SELECT kind, wall, status, gpu_allocated_wall, gpu_declared, component FROM attempts').fetchall()
        final = self.db.execute("SELECT value FROM meta WHERE key='final_wall_seconds'").fetchone()
        complete = all(r[1] is not None and (not r[4] or r[3] is not None) for r in rows)
        return {'wall_seconds': (float(final[0]) if final else self.elapsed()) if complete else None,
                'known_attempt_wall_subtotal_seconds': sum(r[1] for r in rows if r[1] is not None),
                'attempt_wall_seconds': sum(r[1] for r in rows) if complete else None,
                'gpu_allocated_wall_upper_seconds': sum(r[3] for r in rows if r[4]) if complete else None, 'finalized': bool(final), 'tools': len(rows),
                'repairs': sum(r[0] == 'repair' for r in rows),
                'retries': sum(r[0] == 'transient_retry' for r in rows),
                'remote_gpu_unmeasured':any(r[5]=='remote_model' for r in rows),
                'remote_gpu_seconds':None, 'total_gpu_seconds':None, 'complete': complete}

    def run(self, command, *, kind='initial', component='tool', gpu=False, timeout=None, reported=None, child_env=None, capability_fd=None, permit_fd=None):
        if not isinstance(gpu, bool):
            raise ValueError('gpu must be boolean')
        if kind not in {'initial', 'tool', 'repair', 'transient_retry', 'fallback'} or not component:
            raise ValueError('invalid kind or component')
        if kind == 'transient_retry' and (not reported or not reported.get('transient_reason')):
            raise ValueError('transient retry requires reason')
        if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
            raise ValueError('command must be an argument list')
        validate_capability_fd(command,kind,component,gpu,capability_fd)
        validate_permit_fd(command,kind,component,gpu,permit_fd,capability_fd)
        if child_env is not None and (not isinstance(child_env,dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in child_env.items())):
            raise ValueError('child environment must be string mapping')
        with self.exclusive():
            self.verify_authority()
            totals = self.totals()
            if totals['finalized']:
                raise RuntimeError('ledger is finalized')
            if not totals['complete']:
                raise RuntimeError('interrupted ledger has unknown cost; no restart allowed')
            if totals['tools'] >= self.limits['tools'] or (kind == 'repair' and totals['repairs'] >= self.limits['repairs']) or (kind == 'transient_retry' and totals['retries'] >= self.limits['retries']):
                raise LedgerLimitNotStarted('shared budget exhausted')
            remaining = self.limits['wall_seconds'] - totals['wall_seconds']
            if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0):
                raise ValueError('timeout must be positive')
            # Reserve a small shutdown margin; scheduler pauses can still overshoot.
            gpu_remaining = self.limits['gpu_seconds'] - totals['gpu_allocated_wall_upper_seconds'] if gpu else remaining
            deadline = min(remaining - .1, gpu_remaining - .1 if gpu else remaining, timeout if timeout is not None else remaining)
            if deadline <= 0:
                raise LedgerLimitNotStarted('wall or GPU budget exhausted')
            start = time.monotonic()
            now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            cur = self.db.execute("INSERT INTO attempts(kind,component,started_utc,status,reported,gpu_declared) VALUES (?,?,?,'running',?,?)", (kind, component, now, json.dumps(reported) if reported is not None else None, int(gpu)))
            aid = cur.lastrowid
            watcher = None
            control_w = None
            status, code, cpu, reason = 'failed', None, None, None
            child_pid = None
            cancelled = False
            old_handlers = {}
            def cancel(signum, frame):
                nonlocal cancelled
                cancelled = True
            try:
                for sig in (signal.SIGTERM, signal.SIGINT):
                    old_handlers[sig] = signal.signal(sig, cancel)
                control_r, control_w = os.pipe()
                try:
                    watcher = subprocess.Popen([sys.executable, '-m', 'metrics.watchdog', str(control_r)],
                                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                               pass_fds=tuple(x for x in (control_r,capability_fd,permit_fd) if x is not None), start_new_session=True)
                finally:
                    os.close(control_r)
                watcher.stdin.write((json.dumps({'command': command, 'deadline': start + deadline, 'env': child_env,'capability_fd':capability_fd,'permit_fd':permit_fd}) + '\n').encode())
                watcher.stdin.close()
                while watcher.poll() is None:
                    if cancelled and control_w is not None:
                        os.close(control_w)
                        control_w = None
                    time.sleep(.01)
                response = json.loads(watcher.stdout.read())
                watcher.stdout.close()
                status, code, cpu, reason = (response[k] for k in ('status', 'exit_code', 'direct_child_cpu_seconds', 'reason'))
                child_pid = response.get('child_pid')
                if response.get('cleanup') not in {'confirmed', 'not_started'}:
                    status, reason = 'interrupted', 'process group cleanup unconfirmed'
            except BaseException as e:
                reason = type(e).__name__
                status = 'interrupted'
            finally:
                if control_w is not None:
                    os.close(control_w)
                if watcher is not None:
                    if watcher.poll() is None:
                        watcher.wait()
                    if watcher.stdout and not watcher.stdout.closed:
                        watcher.stdout.close()
                    if watcher.stdin and not watcher.stdin.closed:
                        watcher.stdin.close()
                for sig, handler in old_handlers.items():
                    signal.signal(sig, handler)
                wall = None if status == 'interrupted' else time.monotonic() - start
                self.db.execute('UPDATE attempts SET ended_utc=?, wall=?, status=?, exit_code=?, direct_child_cpu=?, reason=?, gpu_allocated_wall=? WHERE id=?',
                                (time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), wall, status, code, cpu, reason, wall if gpu else None, aid))
            return {'id': aid, 'status': status, 'exit_code': code, 'wall_seconds': wall, 'direct_child_cpu_seconds': cpu,
                    'tree_cpu_seconds': None, 'gpu_kernel_seconds': None, 'gpu_allocated_wall_upper_seconds': wall if gpu else None, 'child_pid': child_pid}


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
        if accepted and arm in {'C', 'D', 'E'} and (not isinstance(t.get('pure_p'), bool) or not isinstance(t.get('fallback_used'), bool)):
            raise ValueError('product acceptance requires explicit pure_p and fallback booleans')
        success = accepted and (arm in {'A', 'B'} or (t.get('pure_p') is True and t.get('fallback_used') is False))
        arms.setdefault(arm, []).append((t, success))
    result = {}
    for arm, records in arms.items():
        n = len(records)
        successes = sum(s for _, s in records)
        times = [t.get('wall_seconds') for t, _ in records]
        if any(x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0) for x in times):
            raise ValueError('wall duration must be finite, nonnegative or null')
        complete = all(isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 for x in times)
        closed_tasks = [t for t, _ in records if t['outcome'] == 'completed']
        closed = sorted(t['wall_seconds'] for t in closed_tasks if isinstance(t.get('wall_seconds'), (int, float)) and not isinstance(t['wall_seconds'], bool) and t['wall_seconds'] >= 0)
        closed_complete = len(closed) == len(closed_tasks)
        result[arm] = {'assigned': n, 'successes': successes, 'success_fraction': successes / n,
                       'timeout_fraction': sum(t['outcome'] == 'timeout' for t, _ in records) / n,
                       'all_wall_seconds': sum(times) if complete else None,
                       'wall_seconds_per_success': sum(times) / successes if complete and successes else None,
                       'completed_p95_seconds': closed[math.ceil(.95 * len(closed)) - 1] if closed and closed_complete else None,
                       'cost_status': 'reported' if complete else 'inconclusive',
                       'gpu_seconds_per_success': None, 'gpu_status': 'not_measured'}
    return result
