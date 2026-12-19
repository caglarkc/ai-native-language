import contextlib
import unittest
from unittest.mock import Mock
import generator

class Tensor:
    def __init__(self,value): self.value=value
    def tolist(self): return self.value
class Tok:
    eos_token_id=2; pad_token_id=10; bos_token_id=1
    def apply_chat_template(self,messages,**kwargs): return [1,5,6]
    def decode(self,ids,**kwargs): return "action" if ids==[7] else ""
class Model:
    def __init__(self): self.disabled=False; self.calls=[]; self.generated=[7,2]
    def eval(self): pass
    @contextlib.contextmanager
    def disable_adapter(self):
        self.disabled=True
        try: yield
        finally: self.disabled=False
    def generate(self,**kwargs):
        self.calls.append((self.disabled,kwargs))
        return Tensor([kwargs["input_ids"].value[0]+self.generated])
class TestGenerator(unittest.TestCase):
    def setup_runtime(self):
        m=Model(); t=Tok(); guard=Mock(); guard.input_device.return_value="cuda:0"
        g=generator.PairedGenerator(m,t,lambda x,device:Tensor(x),contextlib.nullcontext,guard,{})
        return m,g,guard
    def test_arm_parity(self):
        m,g,guard=self.setup_runtime()
        for arm in ("baseline","sft"):
            self.assertEqual(g.generate("prompt",arm=arm,do_sample=False,max_new_tokens=384),"action")
        self.assertEqual([x[0] for x in m.calls],[True,False])
        for _,kwargs in m.calls:
            self.assertEqual(kwargs["input_ids"].value,[[1,5,6]])
            self.assertEqual(kwargs["attention_mask"].value,[[1,1,1]])
            self.assertFalse(kwargs["do_sample"]); self.assertEqual(kwargs["num_beams"],1)
            self.assertEqual(kwargs["max_new_tokens"],384)
        self.assertEqual(guard.verify_readiness.call_count,3)
    def test_incomplete_and_trailing(self):
        m,g,_=self.setup_runtime()
        for tokens in ([7],[7,2,8],[7,2,2],[7,10,2],list(range(385))):
            m.generated=tokens
            with self.assertRaises(ValueError): g.generate("p",arm="sft",do_sample=False,max_new_tokens=384)
        with self.assertRaises(ValueError): g.generate("p",arm="sft",do_sample=True,max_new_tokens=384)
    def test_readiness_rejects(self):
        guard=Mock(); guard.verify_readiness.side_effect=ValueError("not ready")
        with self.assertRaises(ValueError): generator.PairedGenerator(Model(),Tok(),None,None,guard,{})
if __name__ == "__main__": unittest.main()
