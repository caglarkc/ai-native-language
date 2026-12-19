import hashlib
import tempfile
import unittest
import paired
import file_handoff as fh
import batch_stage as b

def setup(root):
    tasks = [{"id":str(i), "before":"abc", "instruction":"change", "revision":"r", "path":"src/lib.rs", "start":0, "end":3, "kind":"replace_expr", "base_sha256":hashlib.sha256(b"abc").hexdigest()} for i in range(40)]
    release = {"schema":1,"panel_commitment":"a"*64,"tasks":tasks}
    summary = {"schema":1,"panel_commitment":"a"*64,"task_ids":[t["id"] for t in tasks]}
    rows = [{"id":str(i),"split":"train","before":"a","instruction":"b","after":"c"} for i in range(2)]
    shots = paired.bind_shots(rows,["0","1"],fh.digest(rows))
    return fh.Exchange(root,"run",release,fh.digest(release),summary,fh.digest(summary)),shots

def action(task):
    return {"schema_version":1,"fixture_id":task["id"],"revision":task["revision"],"base_sha256":task["base_sha256"],"operations":[{"kind":task["kind"],"path":task["path"],"start":task["start"],"end":task["end"],"replacement":"z"}]}

class Tests(unittest.TestCase):
    def test_plan_and_submit(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); batch=b.plan(ex,shots)
            self.assertEqual(len(batch["requests"]),80)
            for i in range(0,80,2):
                self.assertEqual(batch["requests"][i]["prompt"],batch["requests"][i+1]["prompt"])
                self.assertEqual([batch["requests"][i]["arm"],batch["requests"][i+1]["arm"]],["baseline","sft"])
            req=b.submit(ex,batch,"0","baseline","ok",lambda _,t:action(t))
            self.assertEqual(req["action_sha256"],fh.digest(req["action"]))
            self.assertEqual(fh.read(ex.path("0","baseline",0,"request")),req)
            with self.assertRaises(FileExistsError): b.submit(ex,batch,"0","baseline","ok",lambda _,t:action(t))
            self.assertIsNone(b.submit(ex,batch,"0","sft","bad",lambda _,t:{}))
            with self.assertRaises(FileExistsError): b.submit(ex,batch,"0","sft","ok",lambda _,t:action(t))
            with self.assertRaises(FileExistsError): b.plan(ex,shots)
    def test_binding_and_prompt(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); batch=b.plan(ex,shots); t=ex.tasks["0"]
            expected=paired.canonical({"schema":"rust-action-v1","task":t,"train_examples":shots.shots})
            self.assertEqual(batch["requests"][0]["prompt"],expected)
            with self.assertRaises(ValueError): b.submit(ex,batch,"unknown","sft","",lambda _,t:action(t))
            altered={**batch,"requests":batch["requests"][:-1]}
            with self.assertRaises(ValueError): b.submit(ex,altered,"0","sft","",lambda _,t:action(t))
if __name__ == "__main__": unittest.main()
