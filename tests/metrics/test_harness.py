import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from metrics.harness import Ledger, event_counts, summarize

ROOT = Path(__file__).resolve().parents[2]


def manifest(arm='E'):
    m = dict.fromkeys(('repository', 'dataset', 'core_bundle', 'model_bundle', 'event_version', 'codebook', 'compiler', 'runtime', 'host', 'precision', 'batching', 'cache', 'seed', 'oracle'))
    m.update(schema_version='1.0', run_id='synthetic', task_id='synthetic', arm=arm, protocol='test-v1')
    return m


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / '.agent-local')
        self.path = str(Path(self.tmp.name) / 'ledger.sqlite')
        self.ledger = Ledger(self.path, manifest(), {'wall_seconds': 5, 'tools': 6, 'repairs': 1, 'retries': 1})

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
        self.ledger = Ledger(self.path, manifest(), {'wall_seconds': 5, 'tools': 6, 'repairs': 1, 'retries': 1})
        self.assertEqual(self.ledger.totals()['tools'], 4)
        self.assertGreater(self.ledger.totals()['wall_seconds'], 0)
        total = self.ledger.finalize()
        self.assertGreater(total, 0)
        with self.assertRaises(RuntimeError): self.runpy('pass')

    def test_timeout_kills_grandchild(self):
        marker = str(Path(self.tmp.name) / 'survived')
        program = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',%r]); time.sleep(3)" % ("import time; time.sleep(1); open(%r,'w').write('bad')" % marker)
        r = self.runpy(program, timeout=.15)
        self.assertEqual(r['status'], 'timeout')
        self.assertIsNone(r['tree_cpu_seconds'])
        time.sleep(1.1)
        self.assertFalse(Path(marker).exists())

    def test_exclusive_ledger_and_interrupted_restart(self):
        with self.ledger.exclusive():
            with self.assertRaises(RuntimeError): Ledger(self.path, manifest(), {'wall_seconds': 5, 'tools': 6, 'repairs': 1, 'retries': 1})
        self.ledger.db.execute("INSERT INTO attempts(kind,component,started_utc,status,gpu_declared) VALUES('tool','test','now','running',0)")
        self.ledger.close()
        self.ledger = Ledger(self.path, manifest(), {'wall_seconds': 5, 'tools': 6, 'repairs': 1, 'retries': 1})
        self.assertFalse(self.ledger.totals()['complete'])
        with self.assertRaises(RuntimeError): self.runpy('pass')

    def test_signal_cancel(self):
        req = {'ledger': str(Path(self.tmp.name) / 'cancel.sqlite'), 'manifest': manifest(), 'command': [sys.executable, '-c', 'import time; time.sleep(3)']}
        path = Path(self.tmp.name) / 'req.json'; path.write_text(json.dumps(req))
        p = subprocess.Popen([sys.executable, '-m', 'metrics', str(path)], cwd=ROOT, stdout=subprocess.PIPE, text=True)
        try:
            for _ in range(100):
                if Path(req['ledger']).exists() and Path(req['ledger']+'-wal').exists():
                    time.sleep(.1); break
                time.sleep(.01)
            p.send_signal(signal.SIGTERM)
            out, _ = p.communicate(timeout=3)
            self.assertEqual(json.loads(out)['status'], 'cancelled')
        finally:
            if p.poll() is None: p.kill(); p.wait()

    def test_simulated_gpu_allocation_upper_bound_and_cap(self):
        self.ledger.close()
        path = str(Path(self.tmp.name) / 'gpu.sqlite')
        self.ledger = Ledger(path, manifest(), {'wall_seconds': 5, 'gpu_seconds': .4})
        r = self.runpy('import time; time.sleep(2)', gpu=True)
        self.assertEqual(r['status'], 'timeout')
        self.assertIsNone(r['gpu_kernel_seconds'])
        self.assertGreater(r['gpu_allocated_wall_upper_seconds'], 0)
        self.assertLess(r['gpu_allocated_wall_upper_seconds'], .4)
        with self.assertRaises(RuntimeError): self.runpy('pass', gpu=True)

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
        tasks[1]['wall_seconds'] = None
        self.assertIsNone(summarize(tasks)['A']['all_wall_seconds'])

    def test_real_java_compile_and_run(self):
        jdk = os.environ.get('JAVA_HOME')
        if not jdk: self.skipTest('JAVA_HOME required for synthetic Java test')
        src = Path(self.tmp.name) / 'Tiny.java'
        src.write_text('class Tiny { public static void main(String[] a) { if (2 + 2 != 4) throw new Error(); } }')
        self.assertEqual(self.ledger.run([jdk+'/bin/javac', '--release', '21', '-d', self.tmp.name, str(src)], component='compile')['status'], 'completed')
        self.assertEqual(self.ledger.run([jdk+'/bin/java', '-cp', self.tmp.name, 'Tiny'], component='test')['status'], 'completed')

if __name__ == '__main__': unittest.main()
