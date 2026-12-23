"""CPU fakes for production worker wiring. These do not execute CUDA or a model."""
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import measure_worker as worker
import launcher
import sys
sys.path.insert(0,str(launcher._REPO/"experiments/egitim/egt05_runtime"))
import preflight, runtime_safety
import test_deterministic_profile as torch_fixture
from test_diagnostic_operator_next import deterministic_profile

class Tests(unittest.TestCase):
    def test_missing_workspace_stops_before_import_or_model(self):
        active={"profile":deterministic_profile()}
        service=SimpleNamespace(_admit=Mock(return_value=({"active":active},{})),safety=runtime_safety)
        with patch.object(worker,"_claim_and_import",return_value=(service,"a"*64)), \
             patch.object(worker.sys,"argv",["worker","request","sha"]), \
             patch.dict(os.environ,{},clear=True):
            with self.assertRaisesRegex(ValueError,"startup environment"): worker.main()

    def test_bound_profile_and_attention_used_in_measurement(self):
        for deterministic in (False,True):
            for scenario in ("ok","drift","hardware","model"):
                if not deterministic and scenario in ("drift","model"): continue
                with self.subTest(deterministic=deterministic,scenario=scenario), tempfile.TemporaryDirectory() as d:
                    profile=deterministic_profile()
                    if not deterministic: profile.pop("determinism")
                    os_digest=hashlib.sha256(b"fixture-os").hexdigest()
                    profile["os_release_sha256"]=os_digest
                    profile["lock_sha256"]="a"*64
                    torch,flags,_=torch_fixture.Tests().fake_torch()
                    torch.version=SimpleNamespace(cuda="12.8");torch.bfloat16="bf16"
                    torch.cuda.is_available=Mock(return_value=True);torch.cuda.device_count=Mock(return_value=1)
                    torch.cuda.is_bf16_supported=Mock(return_value=True);torch.cuda.get_device_name=Mock(return_value="wrong GPU" if scenario=="hardware" else profile["gpu_name"])
                    torch.cuda.get_device_properties=Mock(return_value=SimpleNamespace(total_memory=profile["gpu_total_bytes"]))
                    torch.cuda.get_device_capability=Mock(return_value=(8,0));torch.cuda.synchronize=Mock()
                    class MistralForCausalLM:
                        config=SimpleNamespace(model_type="mistral",_attn_implementation="sdpa")
                        def parameters(self): return []
                    model=MistralForCausalLM()
                    if scenario=="model": model.config=SimpleNamespace(model_type="mistral",_attn_implementation="eager")
                    loader=SimpleNamespace(from_pretrained=Mock(return_value=model))
                    def observe(m,t):
                        self.assertIs(m,model)
                        if scenario=="drift": flags["flash"]=True
                        return {"prompt_tokens":3,"generated_tokens":1,"generation_seconds":1,
                                "peak_cuda_bytes":1,"max_new_tokens":384}
                    kernel=SimpleNamespace(observe=observe)
                    fake_safety=SimpleNamespace(validate_profile=runtime_safety.validate_profile,
                        _sha=lambda _:"a"*64,CUBLAS_WORKSPACE=runtime_safety.CUBLAS_WORKSPACE)
                    service=SimpleNamespace(safety=fake_safety,preflight=preflight,_lease=Mock())
                    active={"profile":profile,"lock_path":"lock","model_root":"model","runtime_root":d}
                    proof={"profile_sha256":"b"*64,"eg07_parity_sha256":"c"*64}
                    subprocess=SimpleNamespace(run=Mock(return_value=SimpleNamespace(stdout="580.82.07\n")))
                    real_path=Path
                    def paths(value):
                        return SimpleNamespace(read_bytes=lambda:b"fixture-os") if value=="/etc/os-release" else real_path(value)
                    with patch.object(worker,"Path",side_effect=paths), \
                         patch.object(worker.platform,"python_version",return_value="3.12.16"), \
                         patch.dict(os.environ,{"CUBLAS_WORKSPACE_CONFIG":runtime_safety.CUBLAS_WORKSPACE},clear=True):
                        with preflight._deterministic_context(torch,profile):
                            if scenario!="ok":
                                with self.assertRaises(ValueError):
                                    worker._measure(service,torch,loader,Mock(),kernel,subprocess,active,proof,"d"*64)
                            else:
                                worker._measure(service,torch,loader,Mock(),kernel,subprocess,active,proof,"d"*64)
                    if scenario=="hardware":
                        loader.from_pretrained.assert_not_called()
                    else:
                        kwargs=loader.from_pretrained.call_args.kwargs
                        self.assertEqual(kwargs.get("attn_implementation"),"sdpa" if deterministic else None)
                    self.assertEqual((real_path(d)/"egt17-capacity-result.json").exists(),scenario=="ok")
