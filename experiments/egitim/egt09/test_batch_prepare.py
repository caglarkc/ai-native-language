import tempfile
import unittest
from unittest.mock import Mock
import batch_prepare as b
import file_handoff as fh
import paired
from test_batch_stage import setup

class Tests(unittest.TestCase):
    def context(self,root):
        ex,_=setup(root)
        release={"schema":1,"panel_commitment":"a"*64,"tasks":list(ex.tasks.values())}
        summary={"schema":1,"panel_commitment":"a"*64,"task_ids":list(ex.tasks)}
        rows=[{"id":str(i),"split":"train","before":"a","instruction":"b","after":"c"} for i in range(2)]
        evidence={k:"proof" for k in b.GATES}; guard=Mock();guard.verify.return_value=True
        counter=Mock();counter.count_user_prompt.return_value=100
        return release,summary,rows,evidence,guard,counter
    def call(self,c):
        r,s,rows,e,g,counter=c
        return b.prepare(r,fh.digest(r),s,fh.digest(s),rows,["0","1"],fh.digest(rows),evidence=e,readiness_guard=g,prompt_counter=counter)
    def test_pairs_and_fixed_prompt(self):
        with tempfile.TemporaryDirectory() as root:
            c=self.context(root); out=self.call(c)
            self.assertEqual(len(out),80)
            self.assertTrue(all(x["status"]=="ready" for x in out))
            for i in range(0,80,2):
                self.assertEqual(out[i]["prompt"],out[i+1]["prompt"])
                self.assertEqual((out[i]["arm"],out[i+1]["arm"]),("baseline","sft"))
            shots=paired.bind_shots(c[2],["0","1"],fh.digest(c[2]))
            self.assertEqual(out[0]["prompt"],paired.canonical({"schema":"rust-action-v1","task":c[0]["tasks"][0],"train_examples":shots.shots}))
            c[4].verify.assert_called_once()
    def test_fail_closed(self):
        with tempfile.TemporaryDirectory() as root:
            c=self.context(root);c[4].verify.return_value=False
            with self.assertRaises(ValueError): self.call(c)
            c=self.context(root);c[4].verify.side_effect=RuntimeError("private sentinel")
            with self.assertRaises(ValueError) as caught: self.call(c)
            self.assertEqual(str(caught.exception), "readiness rejected")
            self.assertTrue(caught.exception.__suppress_context__)
            c=self.context(root);c[5].count_user_prompt.return_value=1665
            out=self.call(c);self.assertEqual(len(out),80)
            self.assertTrue(all(x["status"]=="context_overflow" and "prompt" not in x for x in out))
            c=self.context(root);c[5].count_user_prompt.side_effect=RuntimeError("private content")
            out=self.call(c);self.assertTrue(all(x["status"]=="unavailable" and "prompt" not in x for x in out))
            c=self.context(root);r,s,rows,e,g,counter=c
            with self.assertRaises(ValueError): b.prepare(r,"0"*64,s,fh.digest(s),rows,["0","1"],fh.digest(rows),evidence=e,readiness_guard=g,prompt_counter=counter)
            with self.assertRaises(ValueError): b.prepare(r,fh.digest(r),s,fh.digest(s),rows,["0","1"],"0"*64,evidence=e,readiness_guard=g,prompt_counter=counter)
            with self.assertRaises(ValueError): b.prepare(r,fh.digest(r),s,fh.digest(s),rows,["0","1"],fh.digest(rows),evidence={},readiness_guard=g,prompt_counter=counter)
if __name__=="__main__": unittest.main()
