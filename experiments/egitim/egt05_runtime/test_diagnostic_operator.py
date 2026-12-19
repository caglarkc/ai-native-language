import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock
import diagnostic_operator as op

H="a"*64
class Backend:
    def __init__(self, mismatch=None): self.calls=[]; self.mismatch=mismatch
    def run(self,phase,slot):
        self.calls.append((phase,slot)); ids=[str(i) for i in range(15)]
        sample=ids if phase=="continuous" else ids[:8] if phase=="split_first" else ids[8:]
        step=2 if phase=="split_first" else 4
        result={"phase":phase,"profile":{"gpu":"fixture"},"bundle_sha256":H,"pid":1 if slot=="a" and phase!="resume" else 2 if slot=="b" else 3,"process_nonce":slot+phase,"global_step":step,"sample_ids":sample}
        result.update({k:H for k in op.FINAL_KEYS})
        state={k:H for k in op.SEMANTIC_KEYS}; stages={"run_start":state,"first_backward":state,"step2":state,"published":{"manifest_sha256":H},"restore_pre_forward":state}
        if self.mismatch=="baseline" and slot=="b": stages["step2"]={"wrong":H}
        if self.mismatch=="split" and phase=="split_first": stages["step2"]={"wrong":H}
        if self.mismatch=="restore" and phase=="resume": stages["restore_pre_forward"]={"wrong":H}
        return result,{"stages":stages}
    def compare(self,*args): self.calls.append(("compare","a"))
class Tests(unittest.TestCase):
    def test_matrix(self):
        for mismatch,expected in [(None,5),("baseline",2),("split",3),("restore",4)]:
            backend=Backend(mismatch); ledger=Mock(); args=(backend,{"gpu":"fixture"},{"bundle_sha256":H},[str(i) for i in range(15)],lambda:1,100,1,ledger)
            if mismatch:
                with self.assertRaises(ValueError): op.matrix(*args)
                ledger.record.assert_called_once()
            else:
                self.assertEqual(op.matrix(*args),{"status":"complete"})
            self.assertEqual(len(backend.calls),expected)
    def test_bundle_exclusive_and_verified(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve()
            for name in op.safety.SOURCE_FILES:
                path=root/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(b"synthetic source")
            destination=root/"bundle.json"
            digest=op.make_bundle(root,destination)
            self.assertTrue(op.safety.verify_bundle(root,destination,digest))
            with self.assertRaises(FileExistsError): op.make_bundle(root,destination)
            (root/op.safety.SOURCE_FILES[0]).write_bytes(b"changed")
            with self.assertRaises(ValueError): op.safety.verify_bundle(root,destination,digest)

    def test_deadline_and_disk(self):
        backend=Backend();ledger=Mock()
        with self.assertRaises(ValueError): op.matrix(backend,{"gpu":"fixture"},{"bundle_sha256":H},[str(i) for i in range(15)],lambda:99,100,1,ledger)
        self.assertEqual(backend.calls,[])
        self.assertEqual(op.nested_prediction(8,3,op.safety.MIN_RESERVE),op.safety.MIN_RESERVE+5)
        with self.assertRaises(ValueError): op.nested_prediction(2,3,op.safety.MIN_RESERVE)
if __name__=="__main__": unittest.main()
