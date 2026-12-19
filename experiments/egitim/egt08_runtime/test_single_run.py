import tempfile
import unittest
from pathlib import Path
from single_run import SingleRun, EnvironmentalInterruption, GATES, IDENTITY

class Runtime:
    def __init__(self, interruption=False): self.interruption=interruption; self.seen=[]; self.request_sha="c"*64
    def verify_authorization(self,*args): pass
    def verify_dataset(self,identity): return (128,16)
    def verify_checkpoint(self,item,identity): self.seen.append(item)
    def execute_owned_phase(self,run,identity,checkpoint):
        if self.interruption:
            self.interruption=False
            e=EnvironmentalInterruption(); e.checkpoint=cp(run,identity,16); raise e
        return {"status":"complete","step":32,"checkpoint":cp(run,identity,32)}
def cp(run,identity,step):
    return {"run_id":run,"step":step,"kind":"sft","dataset_sha256":identity["dataset"], **{k:"a"*64 for k in ("manifest_sha256","sampler_sha256","rng_sha256")}}
class TestRun(unittest.TestCase):
    def test_resume_and_single_claim(self):
        with tempfile.TemporaryDirectory() as d:
            r=SingleRun(Path(d),"one"); identity={k:"a"*64 for k in IDENTITY}; gates={k:"b"*64 for k in GATES}; rt=Runtime(True)
            r.begin(gates,identity,rt)
            self.assertEqual(r.execute(rt),"resumable")
            self.assertEqual(r.execute(rt),"complete")
            with self.assertRaises(ValueError): r.execute(rt)
            with self.assertRaises(FileExistsError): r.begin(gates,identity,rt)
            with self.assertRaises(FileExistsError): SingleRun(Path(d),"different").begin(gates,identity,rt)
    def test_bad_checkpoint_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            r=SingleRun(Path(d),"one"); identity={k:"a"*64 for k in IDENTITY}; gates={k:"b"*64 for k in GATES}; rt=Runtime(True)
            r.begin(gates,identity,rt)
            def bad(*args):
                e=EnvironmentalInterruption(); e.checkpoint={"kind":"synthetic"}; raise e
            rt.execute_owned_phase=bad
            with self.assertRaises(ValueError): r.execute(rt)
            with self.assertRaises(ValueError): r.execute(rt)
    def test_gate_and_data_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r=SingleRun(Path(d),"one"); rt=Runtime()
            with self.assertRaises(ValueError): r.begin({}, {k:"a"*64 for k in IDENTITY},rt)
            rt.verify_dataset=lambda x:(127,16)
            with self.assertRaises(ValueError): r.begin({k:"a"*64 for k in GATES},{k:"a"*64 for k in IDENTITY},rt)
    def test_second_interruption_and_step31_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r=SingleRun(Path(d),"one"); identity={k:"a"*64 for k in IDENTITY}; gates={k:"b"*64 for k in GATES}; rt=Runtime(True)
            r.begin(gates,identity,rt); self.assertEqual(r.execute(rt),"resumable")
            rt.interruption=True
            with self.assertRaises(EnvironmentalInterruption): r.execute(rt)
            with self.assertRaises(ValueError): r.execute(rt)
        with tempfile.TemporaryDirectory() as d:
            r=SingleRun(Path(d),"one"); identity={k:"a"*64 for k in IDENTITY}; gates={k:"b"*64 for k in GATES}; rt=Runtime()
            rt.execute_owned_phase=lambda run,ident,checkpoint:{"status":"complete","step":31,"checkpoint":cp(run,ident,31)}
            r.begin(gates,identity,rt)
            with self.assertRaises(ValueError): r.execute(rt)
    def test_explicit_environmental_witness_only_once(self):
        with tempfile.TemporaryDirectory() as d:
            r=SingleRun(Path(d),"one"); identity={k:"a"*64 for k in IDENTITY}; gates={k:"b"*64 for k in GATES}; rt=Runtime()
            r.begin(gates,identity,rt)
            rt.execute_owned_phase=lambda *args: (_ for _ in ()).throw(RuntimeError("unknown"))
            with self.assertRaises(RuntimeError): r.execute(rt)
            rt.verify_interruption=lambda witness,run,ident,start_sha: cp(run,ident,16) if witness=="approved" else (_ for _ in ()).throw(ValueError("no proof"))
            with self.assertRaises(ValueError): r.accept_interruption("unknown",rt)
            self.assertEqual(r.accept_interruption("approved",rt),"resumable")
            with self.assertRaises(ValueError): r.accept_interruption("approved",rt)
            rt.execute_owned_phase=lambda run,ident,checkpoint:{"status":"complete","step":32,"checkpoint":cp(run,ident,32)}
            self.assertEqual(r.execute(rt),"complete")

    def test_cross_run_and_dataset_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r=SingleRun(Path(d),"one"); identity={k:"a"*64 for k in IDENTITY}; rt=Runtime()
            item=cp("other",identity,16)
            with self.assertRaises(ValueError): r._checkpoint(item,identity,rt)
            item=cp("one",identity,16); item["dataset_sha256"]="b"*64
            with self.assertRaises(ValueError): r._checkpoint(item,identity,rt)
if __name__ == "__main__": unittest.main()
