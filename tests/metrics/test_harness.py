import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from types import SimpleNamespace
from metrics.watchdog import stop_group
from pathlib import Path
from metrics.harness import Ledger, event_counts, initialize_authority, summarize

ROOT = Path(__file__).resolve().parents[2]


def manifest(arm='E'):
    m = dict.fromkeys(('repository', 'dataset', 'core_bundle', 'model_bundle', 'event_version', 'codebook', 'compiler', 'runtime', 'host', 'precision', 'batching', 'cache', 'seed', 'oracle'))
    m.update(schema_version='1.0', run_id='synthetic', task_id='synthetic', arm=arm, protocol='test-v1')
    return m


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / '.agent-local')
        self.path = str(Path(self.tmp.name) / 'ledger.sqlite')
        self.authority = str(Path(self.tmp.name) / 'authority')
        initialize_authority(self.authority)
        self.ledger = Ledger(self.path, manifest(), {'wall_seconds': 5, 'tools': 6, 'repairs': 1, 'retries': 1}, authority_root=self.authority)

    def tearDown(self):
        self.ledger.close()
        self.tmp.cleanup()

    def runpy(self, code, **kwargs):
        return self.ledger.run([sys.executable, '-c', code], **kwargs)

    def test_real_failure_fallback_retry_and_restart(self):
        self.assertEqual(self.runpy('raise SystemExit(7)')['exit_code'], 7)
        self.assertEqual(self.runpy('pass', kind='transient_retry', reported={'transient_reason': 'synthetic'})['status'], 'completed')
        self.assertEqual(self.runpy('pass', kind='repair')['status'], 'completed')
        self.assertEqual(self.runpy('pass', kind='fallback')['status'], 'completed')
        with self.assertRaises(RuntimeError): self.runpy('pass', kind='repair')
        with self.assertRaises(RuntimeError): self.runpy('pass', kind='transient_retry', reported={'transient_reason': 'x'})
        self.ledger.close()
        self.ledger = Ledger(self.path, manifest(), {'wall_seconds': 5, 'tools': 6, 'repairs': 1, 'retries': 1}, authority_root=self.authority)
        self.assertEqual(self.ledger.totals()['tools'], 4)
        self.assertGreater(self.ledger.totals()['wall_seconds'], 0)
        total = self.ledger.finalize()
        self.assertGreater(total, 0)
        with self.assertRaises(RuntimeError): self.runpy('pass')

    def test_group_verification_requires_known_zombie_snapshot(self):
        uid = os.getuid()
        fake_ps = lambda state: SimpleNamespace(stdout=f'777 777 {uid} {state}\n')
        with mock.patch('metrics.watchdog.os.killpg', side_effect=PermissionError) as kill, \
             mock.patch('metrics.watchdog.subprocess.run', return_value=fake_ps('Z')):
            self.assertTrue(stop_group(777, .2))
            kill.assert_not_called()
        with mock.patch('metrics.watchdog.os.killpg', side_effect=PermissionError), \
             mock.patch('metrics.watchdog.subprocess.run', return_value=fake_ps('S')):
            self.assertFalse(stop_group(777, .03))
        with mock.patch('metrics.watchdog.os.killpg', side_effect=OSError('unknown')), \
             mock.patch('metrics.watchdog.subprocess.run', return_value=fake_ps('S')):
            self.assertFalse(stop_group(777, .1))
        foreign = SimpleNamespace(stdout=f'777 777 {uid} S\n778 777 {uid + 1} S\n')
        with mock.patch('metrics.watchdog.os.killpg') as kill, \
             mock.patch('metrics.watchdog.subprocess.run', return_value=foreign):
            self.assertFalse(stop_group(777, .1))
            kill.assert_not_called()
        with mock.patch('metrics.watchdog.os.killpg') as kill, \
             mock.patch('metrics.watchdog.subprocess.run', return_value=SimpleNamespace(stdout='bad snapshot')):
            self.assertFalse(stop_group(777, .1))
            kill.assert_called_once_with(777, signal.SIGKILL)

    def test_unconfirmed_cleanup_fails_closed(self):
        # Snapshot is unavailable while the real owned process remains live.
        ready = Path(self.tmp.name) / 'unconfirmed-ready'
        marker = Path(self.tmp.name) / 'unconfirmed-marker'
        worker = ("import json,os,time; open(%r,'w').write(json.dumps({'pid':os.getpid(),'pgid':os.getpgrp()})); "
                  "time.sleep(2); open(%r,'w').write('survived'); time.sleep(10)") % (str(ready), str(marker))
        with mock.patch.dict(os.environ, {'PATH': ''}):
            result = self.runpy(worker, timeout=.8)
        self.assertTrue(ready.exists(), result)
        info = json.loads(ready.read_text())
        self.assertEqual(info['pid'], info['pgid'])
        self.assertEqual(result['status'], 'interrupted')
        self.assertIsNone(result['wall_seconds'])
        time.sleep(2.2)
        self.assertFalse(marker.exists(), result)
        ps = subprocess.run(['ps', '-o', 'pid=,pgid=,stat=', '-p', str(info['pid'])], capture_output=True, text=True)
        self.assertTrue(not ps.stdout.strip() or ps.stdout.strip().split()[-1].startswith('Z'), ps.stdout)
        self.assertFalse(self.ledger.totals()['complete'])
        self.assertIsNone(self.ledger.totals()['gpu_allocated_wall_upper_seconds'])
        with self.assertRaises(RuntimeError): self.runpy('pass')
        with self.assertRaises(RuntimeError): self.ledger.finalize()

    def test_normal_and_nonzero_reap_ready_descendants(self):
        base = Path(self.tmp.name)
        for code in (0, 7):
            ready, marker = base / ('child-ready'+str(code)), base / ('child-marker'+str(code))
            grand = ("import json,os,time; open(%r,'w').write(json.dumps({'pid':os.getpid(),'pgid':os.getpgrp()})); "
                     "time.sleep(1.5); open(%r,'w').write('survived')") % (str(ready), str(marker))
            worker = ("import os,subprocess,sys,time\n"
                      "c=subprocess.Popen([sys.executable,'-c',%r])\n"
                      "p=%r\ndeadline=time.monotonic()+2\n"
                      "while not os.path.exists(p) and time.monotonic()<deadline:\n time.sleep(.01)\n"
                      "sys.exit(%d if os.path.exists(p) else 99)\n") % (grand, str(ready), code)
            result = self.runpy(worker)
            self.assertTrue(ready.exists(), result)
            self.assertEqual(result['status'], 'completed' if code == 0 else 'failed', result)
            self.assertEqual(result['exit_code'], code, result)
            time.sleep(1.7)
            self.assertFalse(marker.exists(), result)

    def test_bounded_fork_race_has_no_surviving_workers(self):
        base = Path(self.tmp.name)
        ready = base / 'fork-ready'
        markers = [str(base / ('fork-marker%d' % i)) for i in range(3)]
        worker = ("import json,os,time\npaths=%r\nchildren=[]\n"
                  "for p in paths:\n pid=os.fork()\n if pid==0:\n  time.sleep(3)\n"
                  "  open(p,'w').write('survived')\n  os._exit(0)\n children.append(pid)\n"
                  "open(%r,'w').write(json.dumps({'pid':os.getpid(),'pgid':os.getpgrp(),'children':children}))\n"
                  "time.sleep(5)\n") % (markers, str(ready))
        result = self.runpy(worker, timeout=1.5)
        self.assertTrue(ready.exists(), result)
        info = json.loads(ready.read_text())
        self.assertEqual(len(info['children']), 3)
        self.assertEqual(info['pid'], info['pgid'])
        self.assertEqual(result['status'], 'timeout', result)
        time.sleep(3.2)
        self.assertFalse(any(Path(p).exists() for p in markers), result)

    def test_timeout_kills_grandchild(self):
        marker = Path(self.tmp.name) / 'survived'
        ready = Path(self.tmp.name) / 'grandchild-ready'
        parent = Path(self.tmp.name) / 'parent-ready'
        grand = ("import json,os,time; open(%r,'w').write(json.dumps({'pid':os.getpid(),"
                 "'pgid':os.getpgrp(),'started':time.monotonic()})); time.sleep(3); "
                 "open(%r,'w').write(json.dumps({'pid':os.getpid(),'pgid':os.getpgrp(),"
                 "'created':time.monotonic()}))") % (str(ready), str(marker))
        program = ("import json,os,subprocess,sys,time; c=subprocess.Popen([sys.executable,'-c',%r]); "
                   "open(%r,'w').write(json.dumps({'pid':os.getpid(),'pgid':os.getpgrp(),"
                   "'child':c.pid,'started':time.monotonic()})); time.sleep(6)") % (grand, str(parent))
        start = time.monotonic()
        r = self.runpy(program, timeout=1.5)
        reason = self.ledger.db.execute('SELECT reason FROM attempts WHERE id=?', (r['id'],)).fetchone()[0]
        time.sleep(3.2)
        info = json.loads(ready.read_text()) if ready.exists() else None
        parent_info = json.loads(parent.read_text()) if parent.exists() else None
        canary = json.loads(marker.read_text()) if marker.exists() else None
        observed_process = None
        if info:
            observed_process = subprocess.run(['ps', '-o', 'pid=,ppid=,pgid=,stat=', '-p', str(info['pid'])],
                                              capture_output=True, text=True).stdout.strip()
        diagnostic = {'result': r, 'reason': reason, 'start': start, 'observed': time.monotonic(),
                      'parent': parent_info, 'grandchild': info, 'marker': canary,
                      'ps_pid_ppid_pgid_state': observed_process}
        self.assertEqual(r['status'], 'timeout', diagnostic)
        self.assertEqual(reason, 'deadline', diagnostic)
        self.assertIsNotNone(parent_info, diagnostic)
        self.assertIsNotNone(info, diagnostic)
        self.assertEqual(info['pid'], parent_info['child'], diagnostic)
        self.assertEqual(info['pgid'], parent_info['pid'], diagnostic)
        self.assertEqual(parent_info['pgid'], parent_info['pid'], diagnostic)
        self.assertIsNone(r['tree_cpu_seconds'], diagnostic)
        self.assertIsNone(canary, diagnostic)

    def test_exclusive_ledger_and_interrupted_restart(self):
        with self.ledger.exclusive():
            with self.assertRaises(RuntimeError): Ledger(self.path, manifest(), {'wall_seconds': 5, 'tools': 6, 'repairs': 1, 'retries': 1}, authority_root=self.authority)
        self.ledger.db.execute("INSERT INTO attempts(kind,component,started_utc,status,gpu_declared) VALUES('tool','test','now','running',0)")
        self.ledger.close()
        self.ledger = Ledger(self.path, manifest(), {'wall_seconds': 5, 'tools': 6, 'repairs': 1, 'retries': 1}, authority_root=self.authority)
        self.assertFalse(self.ledger.totals()['complete'])
        self.assertIsNone(self.ledger.totals()['attempt_wall_seconds'])
        self.assertIsNone(self.ledger.totals()['gpu_allocated_wall_upper_seconds'])
        with self.assertRaises(RuntimeError): self.runpy('pass')

    def test_signal_cancel(self):
        ready = Path(self.tmp.name) / 'cancel-child-ready'
        child = 'import pathlib,sys,time; pathlib.Path(sys.argv[1]).write_text("ready"); time.sleep(3)'
        req = {'ledger': str(Path(self.tmp.name) / 'cancel.sqlite'), 'manifest': dict(manifest(), run_id='cancel-synthetic'), 'authority_root': self.authority, 'command': [sys.executable, '-c', child, str(ready)]}
        path = Path(self.tmp.name) / 'req.json'; path.write_text(json.dumps(req))
        p = subprocess.Popen([sys.executable, '-m', 'metrics', str(path)], cwd=ROOT, stdout=subprocess.PIPE, text=True)
        try:
            for _ in range(300):
                if ready.is_file(): break
                if p.poll() is not None: break
                time.sleep(.01)
            # The watchdog starts this child only after Ledger.run installs
            # its signal handlers; a SQLite WAL alone does not prove readiness.
            self.assertTrue(ready.is_file(), 'supervised child never became ready')
            p.send_signal(signal.SIGTERM)
            out, _ = p.communicate(timeout=3)
            self.assertEqual(json.loads(out)['status'], 'cancelled')
        finally:
            if p.poll() is None: p.kill(); p.wait()

    def test_simulated_gpu_allocation_upper_bound_and_cap(self):
        self.ledger.close()
        path = str(Path(self.tmp.name) / 'gpu.sqlite')
        self.ledger = Ledger(path, dict(manifest(), run_id='gpu-synthetic'), {'wall_seconds': 5, 'gpu_seconds': .4}, authority_root=self.authority)
        r = self.runpy('import time; time.sleep(2)', gpu=True)
        self.assertEqual(r['status'], 'timeout')
        self.assertIsNone(r['gpu_kernel_seconds'])
        self.assertGreater(r['gpu_allocated_wall_upper_seconds'], 0)
        self.assertLess(r['gpu_allocated_wall_upper_seconds'], .4)
        with self.assertRaises(RuntimeError): self.runpy('pass', gpu=True)

    def test_explicit_cli_authority_bootstrap_is_one_time(self):
        authority = Path(self.tmp.name) / 'cli-authority'
        request = Path(self.tmp.name) / 'bootstrap.json'
        request.write_text(json.dumps({'action': 'initialize_authority', 'authority_root': str(authority)}))
        cmd = [sys.executable, '-m', 'metrics', str(request)]
        first = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(json.loads(first.stdout)['authority_root'], str(authority))
        second = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(second.returncode, 0)

    def test_missing_corrupt_and_partial_authority_fail_closed(self):
        self.assertEqual(self.runpy('pass')['status'], 'completed')
        registry = Path(self.authority) / 'registry.sqlite'
        registry.unlink()
        with self.assertRaises(RuntimeError): self.runpy('pass')
        self.ledger.close()
        with self.assertRaises(RuntimeError):
            Ledger(str(Path(self.tmp.name) / 'reset.sqlite'), manifest(), authority_root=self.authority)
        self.assertFalse(registry.exists(), 'ledger must not recreate authority')
        with self.assertRaises(FileExistsError): initialize_authority(self.authority)
        partial = Path(self.tmp.name) / 'partial'; partial.mkdir()
        (partial / 'authority-id').write_text('unfinished')
        with self.assertRaises(RuntimeError): Ledger(str(Path(self.tmp.name) / 'partial.sqlite'), manifest(), authority_root=partial)
        with self.assertRaises(FileExistsError): initialize_authority(partial)
        registry.write_bytes(b'not a database')
        with self.assertRaises((RuntimeError, __import__('sqlite3').DatabaseError)):
            Ledger(str(Path(self.tmp.name) / 'corrupt.sqlite'), manifest(), authority_root=self.authority)
        fresh = str(Path(self.tmp.name) / 'new-authority'); initialize_authority(fresh)
        self.ledger = Ledger(str(Path(self.tmp.name) / 'different.sqlite'), dict(manifest(), run_id='fresh'), authority_root=fresh)

    def test_group_termination_stops_worker_sigterm_and_sigkill(self):
        base = Path(self.tmp.name)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            label = str(sig)
            marker, ready = base / ('survived' + label), base / ('ready' + label)
            worker = "import os,json,time; open(%r,'w').write(json.dumps({'pid':os.getpid(),'pgid':os.getpgrp()})); time.sleep(1); open(%r,'w').write('bad')" % (str(ready), str(marker))
            path = str(base / ('group' + label + '.sqlite'))
            m = dict(manifest(), run_id='group' + label)
            request = {'ledger': path, 'manifest': m, 'authority_root': self.authority,
                       'command': [sys.executable, '-c', worker]}
            req = base / ('group' + label + '.json'); req.write_text(json.dumps(request))
            p = subprocess.Popen([sys.executable, '-m', 'metrics', str(req)], cwd=ROOT,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                for _ in range(200):
                    if ready.exists(): break
                    if p.poll() is not None: self.fail('group owner exited before worker started')
                    time.sleep(.01)
                self.assertTrue(ready.exists())
                worker_info = json.loads(ready.read_text())
                self.assertEqual(worker_info['pid'], worker_info['pgid'])
                os.killpg(p.pid, sig)
                p.wait(timeout=3)
                time.sleep(1.15)
                self.assertFalse(marker.exists(), 'worker survived owner group signal')
                recovered = Ledger(path, m, authority_root=self.authority)
                try:
                    row = recovered.db.execute('SELECT status FROM attempts').fetchone()[0]
                    self.assertEqual(row, 'cancelled' if sig == signal.SIGTERM else 'interrupted')
                    if sig == signal.SIGKILL:
                        self.assertIsNone(recovered.totals()['attempt_wall_seconds'])
                        with self.assertRaises(RuntimeError): recovered.run([sys.executable, '-c', 'pass'])
                finally: recovered.close()
            finally:
                if p.poll() is None: p.kill(); p.wait()

    def test_supervisor_sigkill_stops_owned_process_and_restart_fails_closed(self):
        base = Path(self.tmp.name)
        marker, ready = base / 'survived', base / 'ready'
        worker = "import time; open(%r,'w').write('ready'); time.sleep(1); open(%r,'w').write('bad')" % (str(ready), str(marker))
        path = str(base / 'crash.sqlite')
        request = {'ledger': path, 'manifest': dict(manifest(), run_id='crash'), 'authority_root': self.authority,
                   'command': [sys.executable, '-c', worker]}
        req = base / 'crash.json'; req.write_text(json.dumps(request))
        p = subprocess.Popen([sys.executable, '-m', 'metrics', str(req)], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(200):
                if ready.exists(): break
                if p.poll() is not None: self.fail('supervisor exited before worker started')
                time.sleep(.01)
            self.assertTrue(ready.exists())
            p.kill(); p.wait(timeout=2)
            time.sleep(1.2)
            self.assertFalse(marker.exists(), 'owned worker survived supervisor death')
            recovered = Ledger(path, request['manifest'], authority_root=self.authority)
            try:
                self.assertEqual(recovered.db.execute('SELECT status FROM attempts').fetchone()[0], 'interrupted')
                self.assertIsNone(recovered.totals()['attempt_wall_seconds'])
                with self.assertRaises(RuntimeError): recovered.run([sys.executable, '-c', 'pass'])
            finally: recovered.close()
        finally:
            if p.poll() is None: p.kill(); p.wait()

    def test_identity_cannot_reset_at_other_path_across_process(self):
        request = {'ledger': str(Path(self.tmp.name) / 'other.sqlite'), 'manifest': manifest(),
                   'authority_root': self.authority, 'command': [sys.executable, '-c', 'pass']}
        req = Path(self.tmp.name) / 'other.json'; req.write_text(json.dumps(request))
        p = subprocess.run([sys.executable, '-m', 'metrics', str(req)], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('identity already bound', p.stderr)
        self.assertFalse(Path(request['ledger']).exists())

    def test_replaced_ledger_cannot_reset_budget(self):
        self.ledger.close()
        Path(self.path).unlink()
        Path(self.path).touch()
        with self.assertRaises(RuntimeError):
            Ledger(self.path, manifest(), {'wall_seconds': 5, 'tools': 6, 'repairs': 1, 'retries': 1}, authority_root=self.authority)
        # Restore an object for tearDown; the authority cannot be used for a new run.
        self.ledger = Ledger(str(Path(self.tmp.name) / 'different.sqlite'), dict(manifest(), run_id='different'), authority_root=self.authority)

    def test_competing_processes_cannot_bind_two_paths(self):
        base = Path(self.tmp.name)
        processes = []
        for i in range(2):
            request = {'ledger': str(base / ('race%d.sqlite' % i)),
                       'manifest': dict(manifest(), run_id='race'), 'authority_root': self.authority,
                       'command': [sys.executable, '-c', 'import time; time.sleep(.15)']}
            req = base / ('race%d.json' % i); req.write_text(json.dumps(request))
            processes.append(subprocess.Popen([sys.executable, '-m', 'metrics', str(req)], cwd=ROOT,
                                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        outcomes = [p.communicate(timeout=5) for p in processes]
        self.assertEqual(sorted(p.returncode for p in processes), [0, 1], outcomes)
        self.assertEqual(sum('"status": "completed"' in out for out, _ in outcomes), 1)

    def test_invalid_command_and_timeout_before_launch(self):
        with self.assertRaises(ValueError): self.ledger.run('echo')
        for value in (float('nan'), float('inf'), -1, True):
            with self.assertRaises(ValueError): self.runpy('pass', timeout=value)
        self.assertEqual(self.ledger.totals()['tools'], 0)

    def test_events_and_aggregate(self):
        self.assertEqual(event_counts([{'eventVersion':'0.1','position':0,'role':'forced'}, {'eventVersion':'0.1','position':1,'role':'draft'}])['draft'], 1)
        with self.assertRaises(ValueError): event_counts([{'eventVersion':'0.1','position':1,'role':'input'}])
        tasks = [dict(task_id='x', arm='A', outcome='completed', accepted=True, oracle_ref='independent', wall_seconds=2),
                 dict(task_id='y', arm='A', outcome='failed', accepted=False, wall_seconds=3),
                 dict(task_id='x', arm='E', outcome='completed', accepted=True, oracle_ref='independent', pure_p=False, fallback_used=True, wall_seconds=4),
                 dict(task_id='y', arm='E', outcome='timeout', accepted=False, wall_seconds=6)]
        x = summarize(tasks)
        self.assertEqual(x['A']['wall_seconds_per_success'], 5)
        self.assertEqual(x['E']['successes'], 0)
        self.assertIsNone(x['E']['wall_seconds_per_success'])
        self.assertEqual(x['E']['timeout_fraction'], .5)
        self.assertEqual(x['E']['completed_p95_seconds'], 4)
        tasks[2].pop('fallback_used')
        with self.assertRaises(ValueError): summarize(tasks)
        tasks[2]['fallback_used'] = None
        with self.assertRaises(ValueError): summarize(tasks)
        tasks[2]['fallback_used'] = True
        tasks[1]['wall_seconds'] = float('inf')
        with self.assertRaises(ValueError): summarize(tasks)
        tasks[1]['wall_seconds'] = float('nan')
        with self.assertRaises(ValueError): summarize(tasks)
        tasks[1]['wall_seconds'] = None
        self.assertIsNone(summarize(tasks)['A']['all_wall_seconds'])

    def test_real_java_compile_and_run(self):
        jdk = os.environ.get('JAVA_HOME')
        if not jdk: self.skipTest('JAVA_HOME required for synthetic Java test')
        self.ledger.close()
        self.ledger = Ledger(str(Path(self.tmp.name) / 'java.sqlite'), dict(manifest(), run_id='java-synthetic'),
                             {'wall_seconds': 30}, authority_root=self.authority)
        src = Path(self.tmp.name) / 'Tiny.java'
        src.write_text('class Tiny { public static void main(String[] a) { if (2 + 2 != 4) throw new Error(); } }')
        self.assertEqual(self.ledger.run([jdk+'/bin/javac', '--release', '21', '-d', self.tmp.name, str(src)], component='compile')['status'], 'completed')
        self.assertEqual(self.ledger.run([jdk+'/bin/java', '-cp', self.tmp.name, 'Tiny'], component='test')['status'], 'completed')

class WatchdogBeforeLaunchTest(unittest.TestCase):
    def observe(self, *, expired, owner_gone):
        with tempfile.TemporaryDirectory() as directory:
            marker=Path(directory)/'must-not-start'
            read_fd,write_fd=os.pipe()
            if owner_gone:
                os.close(write_fd);write_fd=None
            try:
                process=subprocess.Popen([sys.executable,'-m','metrics.watchdog',str(read_fd)],cwd=ROOT,
                                         stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                         pass_fds=(read_fd,),text=True)
                os.close(read_fd);read_fd=None
                request={'deadline':time.monotonic()+(-1 if expired else 30),
                         'command':[sys.executable,'-c','import pathlib,sys;pathlib.Path(sys.argv[1]).write_text("started")',str(marker)]}
                output,error=process.communicate(json.dumps(request)+'\n',timeout=5)
                self.assertEqual(process.returncode,0,error);self.assertFalse(marker.exists())
                result=json.loads(output)
                self.assertEqual(result['cleanup'],'not_started');self.assertIsNone(result['child_pid'])
                self.assertIsNone(result['direct_child_cpu_seconds']);self.assertIsNone(result['exit_code'])
                return result
            finally:
                if read_fd is not None:os.close(read_fd)
                if write_fd is not None:os.close(write_fd)

    def test_expired_deadline_is_timeout_and_counted(self):
        result=self.observe(expired=True,owner_gone=False)
        self.assertEqual((result['status'],result['reason']),('timeout','deadline before launch'))
        report=summarize([{'arm':'A','task_id':'x','outcome':result['status'],'accepted':False,'wall_seconds':None}])
        self.assertEqual(report['A']['timeout_fraction'],1.0)
        self.assertIsNone(report['A']['all_wall_seconds'])

    def test_owner_loss_is_cancelled_and_not_timeout(self):
        result=self.observe(expired=False,owner_gone=True)
        self.assertEqual((result['status'],result['reason']),('cancelled','owner gone before launch'))
        report=summarize([{'arm':'A','task_id':'x','outcome':result['status'],'accepted':False,'wall_seconds':None}])
        self.assertEqual(report['A']['timeout_fraction'],0.0)

    def test_simultaneous_deadline_and_owner_loss_is_timeout(self):
        result=self.observe(expired=True,owner_gone=True)
        self.assertEqual((result['status'],result['reason']),('timeout','deadline before launch'))
        report=summarize([{'arm':'A','task_id':'x','outcome':result['status'],'accepted':False,'wall_seconds':None}])
        self.assertEqual(report['A']['timeout_fraction'],1.0)


if __name__ == '__main__': unittest.main()
