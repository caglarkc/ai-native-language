import hashlib
import unittest
import paired as p

class Tokenizer:
    def count_user_prompt(self, text): return len(text)
class Generator:
    def __init__(self): self.calls=[]
    def generate(self, prompt, **kwargs): self.calls.append((prompt, kwargs)); return "action"
class Tests(unittest.TestCase):
    def test_shots_and_paired_prompt(self):
        rows=[{"id":str(i),"split":"train","before":"a","instruction":"change","after":"b"} for i in range(2)]
        shots=p.bind_shots(rows,["0","1"],hashlib.sha256(p.canonical(rows).encode()).hexdigest())
        g=Generator(); task={"id":"x","before":"a","instruction":"change","revision":"1"}
        for arm in ("baseline","sft"):
            calls=[]
            def check(a,t):
                calls.append(1); return ("FAIL","NOT_RUN") if len(calls)==1 else ("PASS","NOT_RUN")
            self.assertEqual(p.evaluate(task, shots,g,lambda a,t:a,check,Tokenizer(),arm)["status"],"check_pass")
        self.assertEqual(g.calls[0][0],g.calls[2][0]); self.assertEqual(g.calls[1][0],g.calls[3][0])
        self.assertEqual(g.calls[0][1]["max_new_tokens"],384)
        with self.assertRaises(ValueError): p.bind_shots(rows,["0","0"],hashlib.sha256(p.canonical(rows).encode()).hexdigest())
    def test_outcome(self):
        rows=[{"task_id":str(i),"baseline":False,"sft":i<4} for i in range(40)]
        result=p.summarize(rows,True)
        self.assertEqual((result["outcome"],result["b"],result["c"]),("pass",4,0))
        self.assertEqual(result["mcnemar_exact_two_sided"],0.125)
        self.assertEqual(p.summarize(rows[:-1],True)["outcome"],"inconclusive")
        self.assertEqual(p.summarize(rows,False)["outcome"],"fail")
        rows[1]["task_id"]=rows[0]["task_id"]
        with self.assertRaises(ValueError): p.summarize(rows,True)
    def test_failures_count(self):
        task={"id":"x","before":"a","instruction":"b","revision":"1"}
        g=Generator()
        result=p.evaluate(task,((1,),(2,)),g,lambda a,t:a,lambda a,t:("PASS","PASS"),Tokenizer(),"baseline")
        self.assertEqual(result["status"],"runtime_failure")
if __name__ == "__main__": unittest.main()
