"""The probe is exercised with fake CUDA; it proves no live GPU property."""
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import diagnostic_operator as op
import guard
import preflight
from test_candidate_hardware import CandidateTests

class Tensor:
    def __matmul__(self, other): return self
    def all(self): return self
    def item(self): return True

class Tests(unittest.TestCase):
    def test_owned_watchdog_kills_hung_child(self):
        with self.assertRaises(TimeoutError):
            preflight._watch([sys.executable,"-I","-B","-c","import time; time.sleep(10)"],b"",0.1,{"PATH":os.environ.get("PATH","")})

    def test_isolated_cli_reaches_admission(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime=Path(directory).resolve(); proof=runtime/"proof.json"
            result=subprocess.run([str(Path(sys.executable).absolute()),"-I","-B",str(Path(op.__file__).resolve()),"preweight",
                                   "--authorization",str(runtime/"missing.json"),"--authorization-sha","invalid",
                                   "--output",str(proof)],cwd=runtime,capture_output=True,text=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertIn("preweight stopped",result.stderr)
            self.assertNotIn("ModuleNotFoundError",result.stderr)
            self.assertFalse(proof.exists())
    def test_cli_weight_free_and_nonempty_model_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve(); model=root/'model'; model.mkdir(); env=root/'env'; env.mkdir()
            now=time.time_ns(); boot=1000000; h='a'*64
            allocation={'wall_start_ns':now-10**9,'boot_start_ns':boot-10**6,'deadline_wall_ns':now+300*10**9,'close_reserve_ns':90*10**9,'historic_ns':6457*10**9,'boot_id_sha256':h}
            snapshot={'selection':'a100-sxm4-80','gpu_name':'NVIDIA A100-SXM4-80GB','gpu_total_bytes':79*2**30,'smi_total_mib':81920,'compute_capability':[8,0],'driver_version':'580.82.07','torch_version':'2.8.0+cu128','cuda_version':'12.8','python_version':'3.12.16','runtime_label':'2026.07','native_bf16':True,'torch_arch_list':['sm_80']}
            repo=root/'sub'/'repo'; source=repo/'experiments'/'egitim'/'egt05_runtime'; source.mkdir(parents=True); operator=source/'diagnostic_operator.py'; operator.write_text('fixture'); lock=root/'lock'; lock.write_text('lock')
            lease=root/'lease'; lease.write_text(json.dumps({**{k:allocation[k] for k in ('wall_start_ns','boot_start_ns','deadline_wall_ns','historic_ns','boot_id_sha256')},'roots':{'environment':str(env),'cache':str(root)}}))
            digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
            auth={'schema':1,'snapshot':snapshot,'allocation':allocation,'runtime_root':str(root),'model_root':str(model),'repo_root':str(repo),'bundle_path':str(root/'bundle'),'bundle_sha256':h,'operator_sha256':digest(operator),'lock_path':str(lock),'lock_sha256':digest(lock),'lease_path':str(lease),'lease_sha256':digest(lease),'run_id':'run','manifest_sha256':h,'predicted_bytes':op.safety.MIN_RESERVE,'new_spend':False}
            ap=root/'auth'; ap.write_text(json.dumps(auth)); out=root/'proof'
            cuda=SimpleNamespace(is_available=lambda:True,device_count=lambda:1,is_bf16_supported=lambda **k:True,get_device_name=lambda i:snapshot['gpu_name'],get_device_properties=lambda i:SimpleNamespace(total_memory=snapshot['gpu_total_bytes']),get_device_capability=lambda i:(8,0),get_arch_list=lambda:['sm_80'],synchronize=lambda:None)
            torch=SimpleNamespace(cuda=cuda,__version__=snapshot['torch_version'],version=SimpleNamespace(cuda='12.8'),ones=lambda *a,**k:Tensor(),bfloat16='bf16',isfinite=lambda x:x,nn=SimpleNamespace(functional=SimpleNamespace(scaled_dot_product_attention=lambda *a:Tensor())))
            old=os.getcwd(); os.chdir(root)
            try:
                with patch.object(op,'__file__',str(operator)), patch.object(op.safety,'_sha',side_effect=lambda p: h if str(p).endswith('/etc/os-release') else digest(Path(p))), patch.object(op.safety,'verify_bundle'), patch.object(op.safety,'check_lease'), patch.object(op.safety,'current_boot_digest',return_value=h), patch.object(op.time,'clock_gettime_ns',return_value=boot,create=True), patch.object(op.time,'CLOCK_BOOTTIME',1,create=True), patch.object(guard,'existing_module',return_value=SimpleNamespace(installed=Mock())), patch.object(preflight,'_deterministic_context',return_value=contextlib.nullcontext()), patch.object(preflight,'_verify_deterministic_context'), patch.dict('sys.modules',{'torch':torch}), patch('sys.prefix',str(env)), patch('platform.python_version',return_value='3.12.16'), patch('subprocess.run',return_value=SimpleNamespace(stdout='NVIDIA A100-SXM4-80GB, 81920, 580.82.07, 8.0\n')), patch.dict(os.environ,{'CUBLAS_WORKSPACE_CONFIG':':4096:8'}):
                    def fake_watch(command,payload,timeout,environment):
                        self.assertEqual(command[1:3],['-I','-B'])
                        self.assertEqual(command[3],str(operator))
                        self.assertLessEqual(timeout,60)
                        self.assertNotIn('PYTHONPATH',environment)
                        self.assertNotIn('LD_PRELOAD',environment)
                        self.assertEqual(environment['CUBLAS_WORKSPACE_CONFIG'],':4096:8')
                        return json.dumps(op._preweight_observe(str(ap),digest(ap))).encode()
                    with patch.object(preflight,'_watch',side_effect=fake_watch):
                        self.assertEqual(op.preweight(str(ap),digest(ap),str(out)),digest(out))
                    with patch.object(preflight,'_watch',return_value=b'{"bad":true}'):
                        with self.assertRaises(ValueError): op.preweight(str(ap),digest(ap),str(root/'bad-result'))
                        self.assertFalse((root/'bad-result').exists())
                    with patch.object(preflight,'_watch',side_effect=TimeoutError('owned child')):
                        with self.assertRaises(TimeoutError): op.preweight(str(ap),digest(ap),str(root/'timed-out'))
                        self.assertFalse((root/'timed-out').exists())
                    self.assertEqual(json.loads(out.read_text())['snapshot'],snapshot)
                    (model/'unexpected').write_text('x')
                    with self.assertRaises(ValueError): op.preweight(str(ap),digest(ap),str(root/'bad'))
            finally: os.chdir(old)
