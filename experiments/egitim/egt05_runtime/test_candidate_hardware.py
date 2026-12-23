"""CPU-only candidate validation; admission remains closed."""
import unittest
import runtime_safety as safety

class CandidateTests(unittest.TestCase):
    def test_candidates(self):
        p = {"selection":"a100-sxm4-80", "gpu_name":"NVIDIA A100-SXM4-80GB", "gpu_total_bytes":79*2**30, "smi_total_mib":81920, "compute_capability":[8,0], "driver_version":"580.82.07", "torch_version":"2.8.0+cu128", "cuda_version":"12.8", "python_version":"3.12.16", "runtime_label":"2026.07", "native_bf16":True, "torch_arch_list":["sm_80"]}
        for name in ("A100-SXM4-80GB", "NVIDIA A100-SXM4-80GB"):
            self.assertTrue(safety.validate_candidate_hardware({**p, "gpu_name":name}))
        g = {**p, "selection":"rtx-pro-6000-server", "gpu_name":"NVIDIA RTX PRO 6000 Blackwell Server Edition", "compute_capability":[12,0], "torch_arch_list":["sm_120"]}
        for size in (44, 90):
            self.assertTrue(safety.validate_candidate_hardware({**g, "gpu_total_bytes":size*2**30, "smi_total_mib":size*1024}))
        vgpu={**g,"gpu_name":"NVIDIA RTX PRO 6000 Blackwell DC-48Q","gpu_total_bytes":44*2**30,"smi_total_mib":44*1024}
        self.assertTrue(safety.validate_candidate_hardware(vgpu))
        with self.assertRaises(ValueError):
            safety.validate_candidate_hardware({**vgpu,"gpu_total_bytes":90*2**30,"smi_total_mib":90*1024})
        for change in ({"gpu_total_bytes":24*2**30, "smi_total_mib":24*1024}, {"gpu_name":"NVIDIA RTX PRO 6000 Blackwell"}, {"native_bf16":False}, {"torch_arch_list":["sm_80"]}, {"cuda_version":"12.0"}, {"compute_capability":[8,9]}):
            with self.subTest(change=change), self.assertRaises(ValueError): safety.validate_candidate_hardware({**g, **change})
        for change in ({"gpu_name":"NVIDIA A100-PCIE-80GB"}, {"smi_total_mib":81919}, {"smi_total_mib":81920.0}, {"compute_capability":[8.0,0]}, {"torch_arch_list":["sm_80","sm_80"]}, {"torch_arch_list":["sm_80","invalid"]}, {"gpu_total_bytes":75*2**30}, {"driver_version":"other"}):
            with self.subTest(change=change), self.assertRaises(ValueError): safety.validate_candidate_hardware({**p, **change})
