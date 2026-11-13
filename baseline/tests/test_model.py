"""Pure fake-backend tests; no model, MLX, or GPU execution."""
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
from baseline.adapters.model import run

ROOT=Path(__file__).resolve().parents[2]

class ModelTest(unittest.TestCase):
    def test_fake_stream_and_input_limit(self):
        mlx=ModuleType('mlx'); mlx.__path__=[]; core=ModuleType('mlx.core')
        core.reset_peak_memory=lambda:None; core.random=SimpleNamespace(seed=lambda _:None)
        core.eval=lambda *a:None; core.synchronize=lambda:None; core.get_peak_memory=lambda:123
        lm=ModuleType('mlx_lm'); samplers=ModuleType('mlx_lm.sample_utils')
        samplers.make_sampler=lambda **_:None
        tok=SimpleNamespace(apply_chat_template=lambda *a,**k:[1,2,3])
        lm.load=lambda *a,**k:(SimpleNamespace(parameters=lambda:[]),tok)
        lm.stream_generate=lambda *a,**k:iter([SimpleNamespace(text='abc',generation_tokens=2,finish_reason='stop',prompt_tokens=3,prompt_tps=3,generation_tps=2)])
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local') as d, patch.dict(sys.modules,{'mlx':mlx,'mlx.core':core,'mlx_lm':lm,'mlx_lm.sample_utils':samplers}):
            path=Path(d); result=run(path,[],path/'output',path/'metrics',max_tokens=20,max_input_tokens=5,receipt_nonce='a'*64)
            self.assertEqual((path/'output').read_text(),'abc'); self.assertEqual(result['input_tokens'],3)
            self.assertEqual(result['output_tokens'],2); self.assertIsNone(result['gpu_kernel_seconds'])
            self.assertEqual(json.loads((path/'metrics').read_text())['status'],'completed')
            with self.assertRaises(ValueError): run(path,[],path/'bad-output',path/'bad-metrics',max_tokens=20,max_input_tokens=2,receipt_nonce='b'*64)
            self.assertEqual(json.loads((path/'bad-metrics').read_text())['status'],'failed')
            lm.stream_generate=lambda *a,**k:iter([SimpleNamespace(text='x'*(4*1024**2+1),generation_tokens=1,finish_reason='length',prompt_tokens=3,prompt_tps=3,generation_tps=1)])
            with self.assertRaisesRegex(ValueError,'output byte limit'):
                run(path,[],path/'large-output',path/'large-metrics',max_tokens=20,max_input_tokens=5,receipt_nonce='c'*64)
            self.assertEqual((path/'large-output').stat().st_size,0)
            self.assertEqual(json.loads((path/'large-metrics').read_text())['status'],'failed')
