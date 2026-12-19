import hashlib
import importlib.util
from pathlib import Path
import unittest
import paired as p

class Tokenizer:
    def count_user_prompt(self, text): return len(text)
class Generator:
    def __init__(self): self.calls=[]
    def generate(self, prompt, **kwargs): self.calls.append((prompt, kwargs)); return "action"
def task():
    return {"id":"x","before":"abc","instruction":"change","revision":"1","path":"src/lib.rs","start":0,"end":3,"kind":"replace_expr","base_sha256":hashlib.sha256(b"abc").hexdigest()}
def action(t):
    return {"schema_version":1,"fixture_id":t["id"],"revision":t["revision"],"base_sha256":t["base_sha256"],"operations":[{"kind":t["kind"],"path":t["path"],"start":t["start"],"end":t["end"],"replacement":"z"}]}
class Tests(unittest.TestCase):
    def test_shots_and_paired_prompt(self):
        rows=[{"id":str(i),"split":"train","before":"a","instruction":"change","after":"b"} for i in range(2)]
        shots=p.bind_shots(rows,["0","1"],hashlib.sha256(p.canonical(rows).encode()).hexdigest())
        g=Generator(); task=globals()["task"]()
        for arm in ("baseline","sft"):
            calls=[]
            def check(a,t):
                calls.append(1); return ("FAIL","NOT_RUN") if len(calls)==1 else ("PASS","NOT_RUN")
            result = p.evaluate(task, shots,g,lambda a,t:action(t),check,Tokenizer(),arm)
            self.assertEqual(result["status"],"check_pass")
            self.assertEqual((result["task_id"], result["arm"], result["private_action"]), ("x",arm,p.bridge_manifest(action(task),task)))
        self.assertEqual(g.calls[0][0],g.calls[2][0]); self.assertEqual(g.calls[1][0],g.calls[3][0])
        self.assertEqual(g.calls[0][1]["max_new_tokens"],384)
        with self.assertRaises(ValueError): p.bind_shots(rows,["0","0"],hashlib.sha256(p.canonical(rows).encode()).hexdigest())
    def test_outcome(self):
        rows=[{"task_id":str(i),"baseline":False,"sft":i<4} for i in range(40)]
        release={"schema":1,"panel_commitment":"a"*64,"task_ids":[str(i) for i in range(40)]}
        digest=hashlib.sha256(p.canonical(release).encode()).hexdigest()
        gates={"action_integrity":True,"safety":True,"required_tests":True}
        result=p.summarize(rows,release,digest,gates)
        self.assertEqual((result["outcome"],result["b"],result["c"]),("pass",4,0))
        self.assertEqual(result["mcnemar_exact_two_sided"],0.125)
        self.assertEqual(p.summarize(rows[:-1],release,digest,gates)["outcome"],"inconclusive")
        self.assertEqual(p.summarize(rows,release,digest,{**gates,"safety":False})["outcome"],"fail")
        altered = [dict(row) for row in rows]
        altered[-1]["task_id"] = "not-in-panel"
        with self.assertRaises(ValueError): p.summarize(altered,release,digest,gates)
        with self.assertRaises(ValueError): p.summarize(rows,release,"0"*64,gates)
        with self.assertRaises(ValueError): p.summarize(rows,release,digest,{})
        rows[1]["task_id"]=rows[0]["task_id"]
        with self.assertRaises(ValueError): p.summarize(rows,release,digest,gates)
    def test_failures_count(self):
        task=globals()["task"]()
        g=Generator()
        with self.assertRaises(ValueError):
            p.evaluate(task,((1,),(2,)),g,lambda a,t:action(t),lambda a,t:("PASS","PASS"),Tokenizer(),"baseline")
        rows=[{"id":str(i),"split":"train","before":"a","instruction":"b","after":"c"} for i in range(2)]
        shots=p.bind_shots(rows,["0","1"],hashlib.sha256(p.canonical(rows).encode()).hexdigest())
        with self.assertRaises(AttributeError): shots._shots=()
        result=p.evaluate(task,shots,g,lambda a,t:action(t),lambda a,t:("PASS","PASS"),Tokenizer(),"baseline")
        self.assertEqual(result["status"],"runtime_failure")
    def test_span_count_and_original_repair(self):
        rows=[{"id":str(i),"split":"train","before":"a","instruction":"b","after":"c"} for i in range(2)]
        shots=p.bind_shots(rows,["0","1"],hashlib.sha256(p.canonical(rows).encode()).hexdigest())
        for kind in ("replace_expr", "replace_fn_body"):
            t=task(); t["kind"]=kind
            a=action(t); a["operations"][0]["start"]=1
            with self.assertRaises(ValueError): p.validate_bound_action(a,t)
            a=action(t); a["operations"].append(dict(a["operations"][0]))
            with self.assertRaises(ValueError): p.validate_bound_action(a,t)
            seen=[]
            def check(a,original):
                seen.append((a,dict(original))); original["before"]="mutated"; a["operations"][0]["replacement"]="mutated"
                return ("FAIL","NOT_RUN") if len(seen)==1 else ("PASS","NOT_RUN")
            out=p.evaluate(t,shots,Generator(),lambda response,original: action(original),check,Tokenizer(),"sft")
            self.assertEqual(out["status"],"check_pass")
            self.assertEqual([r[1]["before"] for r in seen],["abc","abc"])
            self.assertEqual(out["private_action"]["operations"][0]["replacement"],"z")
    def test_real_egt18_manifest_abi(self):
        path=Path(__file__).resolve().parents[3] / "scripts/egt18/manifest.py"
        spec=importlib.util.spec_from_file_location("egt18_manifest",path)
        m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        for kind in ("replace_expr", "replace_fn_body"):
            t=task(); t["kind"]=kind
            manifest=p.bridge_manifest(action(t),t)
            result=m.apply_manifest(p.canonical(manifest).encode(),t["before"].encode(),t["id"],t["revision"])
            self.assertEqual(result,b"z")
            bad=action(t); bad["operations"][0]["path"]="src/other.rs"
            with self.assertRaises(ValueError): p.bridge_manifest(bad,t)
if __name__ == "__main__": unittest.main()
