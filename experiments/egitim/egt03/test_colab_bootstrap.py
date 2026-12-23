"""Synthetic CPU-only scanner and offline pip fixture. No network or model."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import colab_bootstrap as boot

class Tests(unittest.TestCase):
    def test_vanished_owned_entry_restarts_whole_scan(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();env=root/'environment';env.mkdir();other=root/'other';other.mkdir()
            (other/'stable').write_text('retained');transient=env/'temp.pyc.123';transient.write_text('temporary')
            original=os.lstat;hits=[]
            def unstable(path,*args,**kwargs):
                if Path(path)==transient and not hits:
                    hits.append(1);transient.replace(env/'final.pyc')
                    return original(path,*args,**kwargs)
                return original(path,*args,**kwargs)
            with patch.object(boot.os,'lstat',side_effect=unstable):
                measured=boot.scan(root,(env,),lambda:True)
            self.assertEqual(hits,[1]);self.assertEqual((env/'final.pyc').read_text(),'temporary')
            self.assertEqual(measured,boot.scan(root))
            outsider=other/'gone';outsider.write_text('x')
            def foreign(path,*args,**kwargs):
                if Path(path)==outsider: raise FileNotFoundError(str(path))
                return original(path,*args,**kwargs)
            with patch.object(boot.os,'lstat',side_effect=foreign),self.assertRaises(ValueError):
                boot.scan(root,(env,),lambda:True)

    def test_rename_then_child_exit_zero_within_scan(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();env=root/'environment';env.mkdir()
            transient=env/'polyconfig.cpython-312.pyc.123';transient.write_text('retained bytes')
            original=os.lstat;active=[True];samples=[]
            def running(): samples.append(active[0]);return active[0]
            def renamed(path,*args,**kwargs):
                if Path(path)==transient and active[0]:
                    transient.replace(env/'polyconfig.cpython-312.pyc');active[0]=False
                    return original(path,*args,**kwargs)
                return original(path,*args,**kwargs)
            with patch.object(boot.os,'lstat',side_effect=renamed):
                size=boot.scan(root,(env,),running)
            self.assertEqual(samples,[True,False])
            self.assertEqual((env/'polyconfig.cpython-312.pyc').read_text(),'retained bytes')
            self.assertEqual(size,boot.scan(root))

    def test_churn_exhaustion_and_dead_process_fail(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();env=root/'environment';env.mkdir();item=env/'vanishing';item.write_text('x')
            original=os.lstat;hits=[]
            def unstable(path,*args,**kwargs):
                if Path(path)==item: hits.append(1);raise FileNotFoundError(str(path))
                return original(path,*args,**kwargs)
            with patch.object(boot.os,'lstat',side_effect=unstable),self.assertRaisesRegex(ValueError,'unstable'):
                boot.scan(root,(env,),lambda:True)
            self.assertEqual(len(hits),boot.MAX_ATTEMPTS)
            with patch.object(boot.os,'lstat',side_effect=unstable),self.assertRaises(ValueError):
                boot.scan(root,(env,),lambda:False)

    def test_exact_fresh_lib64_only_and_unsafe_entries(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();env=root/'environment';env.mkdir();(env/'lib').mkdir()
            (env/'lib64').symlink_to('lib')
            self.assertGreater(boot.scan(root,fresh_env=env),0)
            with self.assertRaises(ValueError): boot.scan(root)
            boot._remove_fresh_lib64(env);self.assertFalse(os.path.lexists(env/'lib64'))
            (env/'lib64').symlink_to('../other')
            with self.assertRaises(ValueError):boot._remove_fresh_lib64(env)
            (env/'lib64').unlink(); f=env/'f';f.write_text('x');os.link(f,env/'hard')
            with self.assertRaises(ValueError):boot.scan(root)
            (env/'hard').unlink();f.chmod(0o666)
            with self.assertRaises(ValueError):boot.scan(root)

    def test_cross_device_and_io_errors_fail_without_retry(self):
        import errno
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();env=root/'env';env.mkdir();item=env/'item';item.write_text('x')
            original=os.lstat
            def foreign_device(path,*args,**kwargs):
                result=original(path,*args,**kwargs)
                if Path(path)==item:
                    values=list(result);values[2]+=1;return os.stat_result(values)
                return result
            with patch.object(boot.os,'lstat',side_effect=foreign_device),self.assertRaisesRegex(ValueError,'device'):
                boot.scan(root,(env,),lambda:True)
            for error in (PermissionError('denied'),OSError(errno.EIO,'io failure')):
                hits=[]
                def broken(path,*args,**kwargs):
                    if Path(path)==item: hits.append(1);raise error
                    return original(path,*args,**kwargs)
                with patch.object(boot.os,'lstat',side_effect=broken),self.assertRaises(type(error)):
                    boot.scan(root,(env,),lambda:True)
                self.assertEqual(len(hits),1)

    def test_root_and_mutable_base_replacement_and_deadline_fail(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();env=root/'env';env.mkdir();(env/'item').write_text('x')
            with self.assertRaisesRegex(TimeoutError,'deadline'):
                boot.scan(root,check=lambda: (_ for _ in ()).throw(TimeoutError('deadline')))
            env.rename(root/'former')
            with self.assertRaisesRegex(ValueError,'mutable root missing'):
                boot.scan(root,(env,),lambda:True)

    def test_root_replaced_during_retry_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            parent=Path(d).resolve();root=parent/'project';root.mkdir();env=root/'env';env.mkdir()
            item=env/'ephemeral';item.write_text('x'); original=os.lstat; changed=[]
            def replace_root(path,*args,**kwargs):
                if Path(path)==item and not changed:
                    changed.append(True);root.rename(parent/'old');root.mkdir()
                    return original(path,*args,**kwargs)
                return original(path,*args,**kwargs)
            with patch.object(boot.os,'lstat',side_effect=replace_root),self.assertRaisesRegex(ValueError,'root replaced'):
                boot.scan(root,(env,),lambda:True)

    def test_timeout_reaps_only_owned_process(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();pidfile=root/'pid';sibling=subprocess.Popen([sys.executable,'-c','import time;time.sleep(15)'],start_new_session=True)
            try:
                command=[sys.executable,'-B','-c',"import os,time;from pathlib import Path;Path(%r).write_text(str(os.getpid()));time.sleep(15)" % str(pidfile)]
                clean={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'HOME':str(root),'TMPDIR':str(root)}
                with patch.object(boot,'_clock',return_value=0),patch.object(boot,'MIN_FREE',0), \
                     patch.object(boot,'MODEL_RESERVE',0),patch.object(boot,'RECOVERY_RESERVE',0), \
                     patch.object(boot,'TRANSIENT_RESERVE',0):
                    with self.assertRaises(TimeoutError):boot._run(command,clean,root,1,1,2,(),1)
                self.assertIsNone(sibling.poll())
                with self.assertRaises(ProcessLookupError):os.kill(int(pidfile.read_text()),0)
            finally:
                sibling.terminate();sibling.wait(timeout=5)

    def test_bad_lock_rejects_before_any_child(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            with patch.object(boot,'_owned_root',return_value=root),patch.object(boot.sys,'version_info',(3,12,16)), \
                 patch.object(boot.sys,'platform','linux'),patch.object(boot.platform,'machine',return_value='x86_64'), \
                 patch.object(boot,'_clock',return_value=0),patch.object(boot,'_regular_hash',return_value='0'*64), \
                 patch.object(boot.subprocess,'Popen') as spawn:
                with self.assertRaisesRegex(ValueError,'fingerprint'): boot.stage(root,1,1,2,5722,'a'*64)
                spawn.assert_not_called()

    def test_bad_source_rejects_before_any_child(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();helper=root/'runtime/secondary/repo/experiments/egitim/egt03/colab_bootstrap.py'
            with patch.object(boot,'_owned_root',return_value=root),patch.object(boot.sys,'version_info',(3,12,16)), \
                 patch.object(boot.sys,'platform','linux'),patch.object(boot.platform,'machine',return_value='x86_64'), \
                 patch.object(boot,'_clock',return_value=0),patch.object(boot,'__file__',str(helper)), \
                 patch.object(boot,'_regular_hash',side_effect=[boot.LOCK_SHA,boot.PROFILE_SHA,'0'*64]), \
                 patch.object(boot.subprocess,'Popen') as spawn:
                with self.assertRaisesRegex(ValueError,'source fingerprint'):boot.stage(root,1,1,2,5722,'a'*64)
                spawn.assert_not_called()

    def test_nonzero_exit_never_succeeds(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();clean={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'HOME':str(root),'TMPDIR':str(root)}
            with patch.object(boot,'_clock',return_value=0),patch.object(boot,'MIN_FREE',0), \
                 patch.object(boot,'MODEL_RESERVE',0),patch.object(boot,'RECOVERY_RESERVE',0), \
                 patch.object(boot,'TRANSIENT_RESERVE',0):
                with self.assertRaisesRegex(RuntimeError,'subprocess failed'):
                    boot._run([sys.executable,'-B','-c','raise SystemExit(7)'],clean,root,1,1,2,(),10)

    def test_stable_owned_size_allows_free_space_variation(self):
        first={'used_bytes':100,'free_bytes':1000,'reserve_bytes':200}
        second={'used_bytes':100,'free_bytes':900,'reserve_bytes':200}
        with patch.object(boot,'budget',side_effect=[first,second]):
            self.assertEqual(boot.stable_final_budget('/unused')['free_bytes'],900)
        with patch.object(boot,'budget',side_effect=[first,{**second,'used_bytes':101}]):
            with self.assertRaisesRegex(ValueError,'unstable'):boot.stable_final_budget('/unused')

    def test_clock_close_reserve_and_recovery_budget(self):
        second=10**9
        self.assertEqual(boot._clock(100*second,50*second,1900*second,101*second,51*second),second)
        with self.assertRaises(TimeoutError):boot._clock(100*second,50*second,1900*second,1810*second,1760*second)
        self.assertEqual(boot.CLOSE_RESERVE,90)
        with self.assertRaises(ValueError):boot._clock(100*second,50*second,1900*second,99*second,51*second)
        with self.assertRaises(ValueError):boot._clock(100*second,50*second,1900*second,101*second,51*second,historic_seconds=5721)
        self.assertEqual(boot._clock(100*second,50*second,1900*second,101*second,51*second,historic_seconds=6000),second)
        self.assertEqual(boot.MODEL_RESERVE+boot.TRANSIENT_RESERVE+boot.RECOVERY_RESERVE,24505083892+16*1024**2+4*1024**3)

    @unittest.skipUnless(sys.platform=='linux','Linux provider-mode diagnostic')
    def test_unrestricted_linux_venv_modes_diagnostic(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();env=root/'environment'
            subprocess.run([sys.executable,'-I','-B','-m','venv','--copies','--without-pip',str(env)],
                           check=True,timeout=35,umask=0o002,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            unsafe=[]
            for base,dirs,files in os.walk(env,followlinks=False):
                for name in dirs+files:
                    path=Path(base)/name;st=path.lstat()
                    if not path.is_symlink() and st.st_mode&0o022:
                        unsafe.append((str(path.relative_to(env)),oct(st.st_mode&0o777)))
            unsafe.sort()
            print('unrestricted synthetic venv modes:',unsafe[:12])
            self.assertTrue(unsafe)
            with self.assertRaisesRegex(ValueError,'permissions'):
                boot.scan(root,fresh_env=env)

    def test_real_venv_under_parent_umask_0002_has_safe_modes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();env=root/'environment';tmp=root/'tmp';tmp.mkdir()
            clean={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'HOME':str(tmp),'TMPDIR':str(tmp)}
            before=os.umask(0o002)
            try:
                with patch.object(boot,'_clock',return_value=0),patch.object(boot,'MIN_FREE',0), \
                     patch.object(boot,'MODEL_RESERVE',0),patch.object(boot,'RECOVERY_RESERVE',0), \
                     patch.object(boot,'TRANSIENT_RESERVE',0):
                    try:
                        boot._run(boot._venv_command(env),
                                  clean,root,1,1,2,(env,tmp),35,fresh_env=env)
                    except ValueError as exc:
                        # Only relative paths and modes from this synthetic owned
                        # test directory are shown for cross-platform diagnosis.
                        unsafe=[]
                        if env.exists():
                            for base,dirs,files in os.walk(env,followlinks=False):
                                for name in dirs+files:
                                    path=Path(base)/name;st=path.lstat()
                                    if not path.is_symlink() and st.st_mode&0o022:
                                        unsafe.append((str(path.relative_to(env)),oct(st.st_mode&0o777)))
                        self.fail('fresh venv unsafe modes: '+repr(unsafe[:12])+'; '+str(exc))
                    boot._remove_fresh_lib64(env)
                    boot.scan(root)
                    for name in ('activate','activate.csh','activate.fish','Activate.ps1'):
                        self.assertFalse((env/'bin'/name).exists())
                    for name in ('python','python3',f'python3.{sys.version_info[1]}'):
                        path=env/'bin'/name
                        if path.exists() and not path.is_symlink(): self.assertFalse(path.stat().st_mode&0o022)
            finally:
                os.umask(before)

    def test_stage_entry_sequences_real_venv_offline_pip_and_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();repo=root/'runtime/secondary/repo/experiments/egitim/egt03';repo.mkdir(parents=True)
            wheels=root/'wheels';wheels.mkdir();wheel=wheels/'tinyfixture-0.0.1-py3-none-any.whl'
            with zipfile.ZipFile(wheel,'w') as z:
                z.writestr('tinyfixture/__init__.py','VALUE = 1\n')
                z.writestr('tinyfixture-0.0.1.dist-info/METADATA','Metadata-Version: 2.1\nName: tinyfixture\nVersion: 0.0.1\n')
                z.writestr('tinyfixture-0.0.1.dist-info/WHEEL','Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
                z.writestr('tinyfixture-0.0.1.dist-info/RECORD','')
            wheel_sha=hashlib.sha256(wheel.read_bytes()).hexdigest();lock=repo/'requirements.lock'
            lock.write_text('tinyfixture==0.0.1 --hash=sha256:'+wheel_sha+'\n')
            profile=repo/'runtime_profile.py';profile.write_text('pass\n')
            helper=repo/'colab_bootstrap.py';helper.write_text('synthetic helper pin\n');source_sha=hashlib.sha256(helper.read_bytes()).hexdigest()
            lock_sha=hashlib.sha256(lock.read_bytes()).hexdigest();profile_sha=hashlib.sha256(profile.read_bytes()).hexdigest()
            original_run=boot._run;seen=[]
            def offline_seam(argv,*args,**kwargs):
                # The production entry builds the command. Only this test seam
                # substitutes a prebuilt owned wheel and never accesses a network.
                seen.append(list(argv))
                if 'install' in argv:
                    idx=argv.index('--index-url');argv=argv[:idx]+['--no-index','--find-links',str(wheels)]+argv[idx+2:]
                return original_run(argv,*args,**kwargs)
            with patch.object(boot,'_owned_root',return_value=root),patch.object(boot.sys,'version_info',(3,12,16)), \
                 patch.object(boot.sys,'platform','linux'),patch.object(boot.platform,'machine',return_value='x86_64'), \
                 patch.object(boot,'_clock',return_value=1),patch.object(boot,'MIN_FREE',0), \
                 patch.object(boot,'MODEL_RESERVE',0),patch.object(boot,'RECOVERY_RESERVE',0), \
                 patch.object(boot,'TRANSIENT_RESERVE',0),patch.object(boot,'LOCK_SHA',lock_sha), \
                 patch.object(boot,'PROFILE_SHA',profile_sha),patch.object(boot,'__file__',str(helper)), \
                 patch.object(boot,'_run',side_effect=offline_seam):
                previous_umask=os.umask(0o002)
                try: proof_sha=boot.stage(root,1,1,2,6000,source_sha)
                finally: os.umask(previous_umask)
                proof=json.loads((root/'bootstrap-proof.json').read_text())
                self.assertEqual(hashlib.sha256((root/'bootstrap-proof.json').read_bytes()).hexdigest(),proof_sha)
                self.assertEqual(proof['historic_seconds'],6000);self.assertEqual(proof['source_sha256'],source_sha)
                self.assertTrue(proof['subprocesses_reaped'])
                self.assertEqual(set(proof['stages']),{'venv','install','pip_check','metadata'})
                self.assertEqual(len(seen),4);self.assertIn('--require-hashes',seen[1]);self.assertIn('--no-compile',seen[1])
                self.assertFalse(os.path.lexists(root/'environment/lib64'))
                self.assertEqual(seen[0],boot._venv_command(root/'environment'))
                for name in ('activate','activate.csh','activate.fish','Activate.ps1'):
                    self.assertFalse((root/'environment/bin'/name).exists())
                with self.assertRaisesRegex(ValueError,'already exists'):boot.stage(root,1,1,2,6000,source_sha)
                self.assertEqual(len(seen),4)

    def test_offline_hash_pinned_wheel_through_owned_runner(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();env=root/'environment';tmp=root/'tmp';tmp.mkdir();wheels=root/'wheels';wheels.mkdir()
            wheel=wheels/'tinyfixture-0.0.1-py3-none-any.whl'
            with zipfile.ZipFile(wheel,'w') as z:
                z.writestr('tinyfixture/__init__.py','VALUE = 1\n')
                z.writestr('tinyfixture-0.0.1.dist-info/METADATA','Metadata-Version: 2.1\nName: tinyfixture\nVersion: 0.0.1\n')
                z.writestr('tinyfixture-0.0.1.dist-info/WHEEL','Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n')
                z.writestr('tinyfixture-0.0.1.dist-info/RECORD','')
            sha=hashlib.sha256(wheel.read_bytes()).hexdigest();lock=root/'fixture.lock'
            lock.write_text('tinyfixture==0.0.1 --hash=sha256:'+sha+'\n')
            clean={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'HOME':str(tmp),'TMPDIR':str(tmp),
                   'PIP_CONFIG_FILE':os.devnull,'PIP_NO_INPUT':'1','PYTHONDONTWRITEBYTECODE':'1'}
            argv=[sys.executable,'-I','-B','-m','pip','--python',str(env/'bin/python'),'install',
                  '--no-index','--find-links',str(wheels),'--no-compile','--no-cache-dir',
                  '--require-hashes','--only-binary',':all:','-r',str(lock)]
            with patch.object(boot,'_clock',return_value=0),patch.object(boot,'MIN_FREE',0), \
                 patch.object(boot,'MODEL_RESERVE',0),patch.object(boot,'RECOVERY_RESERVE',0), \
                 patch.object(boot,'TRANSIENT_RESERVE',0):
                boot._run(boot._venv_command(env),
                          clean,root,1,1,2,(env,tmp),35,fresh_env=env)
                boot._remove_fresh_lib64(env)
                report=boot._run(argv,clean,root,1,1,2,(env,tmp),30)
                self.assertGreater(report['budget']['used_bytes'],0)
                self.assertTrue((next((env/'lib').glob('python*/site-packages/tinyfixture/__init__.py'))).is_file())
                self.assertFalse(list(env.rglob('*.pyc')))
                check=[sys.executable,'-I','-B','-m','pip','--python',str(env/'bin/python'),'check']
                boot._run(check,clean,root,1,1,2,(env,tmp),30)

if __name__=='__main__': unittest.main()
