"""CPU contract tests. Fake torch proves admission wiring, not CUDA determinism."""
import contextlib
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import diagnostic_operator as op
import preflight
import runtime_safety as safety
from test_diagnostic_operator_next import plan, profile, deterministic_profile

class Tests(unittest.TestCase):
    def test_profile_identity_and_legacy_digest(self):
        legacy=profile()
        alternate=deterministic_profile()
        self.assertNotEqual(safety.profile_digest(legacy),safety.profile_digest(alternate))
        safety.check_checkpoint_profile({},legacy)
        safety.check_checkpoint_profile({"profile":safety.profile_digest(alternate)},alternate)
        for identity, p in (({},alternate),({"profile":safety.profile_digest(legacy)},alternate),
                            ({"profile":safety.profile_digest(alternate)},legacy)):
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                safety.check_checkpoint_profile(identity,p)
        for bad in ("", "unknown", True, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                safety.validate_profile({**alternate,"determinism":bad})
        for change in ({"gpu_name":"A100-PCIE-40GB"}, {"allocation_family":"G4"},
                       {"gpu_total_bytes":85899345920}, {"compute_capability":[8,9]},
                       {"torch_version":"2.8.0"}, {"runtime_label":"2026.08"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                safety.validate_profile({**alternate,**change})
        with self.assertRaises(ValueError): safety.require_default_profile(alternate)
        safety.require_default_profile(legacy)

    def test_plan_requires_exact_same_profile_in_both_slots(self):
        with tempfile.TemporaryDirectory() as d:
            p=plan(Path(d)); p["profile"]=deterministic_profile()
            digest=safety.profile_digest(p["profile"])
            for slot in ("primary","secondary"): p[slot]["identity"]={"profile":digest}
            self.assertTrue(op._validate_plan_shape(p))
            for forged in ("a"*64,None):
                p["secondary"]["identity"]={"profile":forged}
                with self.assertRaises(ValueError): op._validate_plan_shape(p)

    def fake_torch(self):
        flags={"math":True,"flash":False,"mem":False,"cudnn":False}
        cuda=SimpleNamespace(is_initialized=Mock(return_value=False))
        backend=SimpleNamespace(**{name+"_sdp_enabled":lambda k=key:flags[k] for name,key in
                                  (("math","math"),("flash","flash"),("mem_efficient","mem"),("cudnn","cudnn"))})
        context=Mock(return_value=contextlib.nullcontext())
        torch=SimpleNamespace(__version__="2.8.0+cu128",cuda=cuda,
            use_deterministic_algorithms=Mock(),are_deterministic_algorithms_enabled=Mock(return_value=True),
            is_deterministic_algorithms_warn_only_enabled=Mock(return_value=False),
            nn=SimpleNamespace(attention=SimpleNamespace(sdpa_kernel=context,SDPBackend=SimpleNamespace(MATH="math"))),
            backends=SimpleNamespace(cuda=backend))
        return torch,flags,context

    def test_startup_and_effective_backend_fail_closed(self):
        torch,flags,context=self.fake_torch()
        legacy=profile(); alt={**legacy,"determinism":safety.DETERMINISTIC_CUDA}
        with patch.dict(os.environ,{},clear=True):
            with preflight._deterministic_context(torch,legacy): pass
            torch.use_deterministic_algorithms.assert_not_called()
            with self.assertRaises(ValueError): preflight._deterministic_context(torch,alt)
        with patch.dict(os.environ,{"CUBLAS_WORKSPACE_CONFIG":":4096:8"},clear=True):
            with preflight._deterministic_context(torch,alt): preflight._verify_deterministic_context(torch,alt)
            torch.use_deterministic_algorithms.assert_called_once_with(True,warn_only=False)
            context.assert_called_once_with(["math"])
            for key in ("flash","mem","cudnn"):
                flags[key]=True
                with self.subTest(backend=key),self.assertRaises(ValueError): preflight._verify_deterministic_context(torch,alt)
                flags[key]=False
            flags["math"]=False
            with self.assertRaises(ValueError): preflight._verify_deterministic_context(torch,alt)
            torch.cuda.is_initialized.return_value=True
            with self.assertRaises(ValueError): preflight._deterministic_context(torch,alt)
            torch.cuda.is_initialized.return_value=False
            torch.__version__="2.7.0"
            with self.assertRaises(ValueError): preflight._deterministic_context(torch,alt)
