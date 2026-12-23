import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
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
    def test_authenticated_reply_bytes_and_foreign_identity_fail_closed(self):
        for mode in ('wrong_sha','foreign','missing','fifo'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as root:
                ex,shots=setup(root);batch=b.plan(ex,shots)
                req=b.submit(ex,batch,'0','baseline','ok',lambda _,t:action(t))
                reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,
                       'task_id':'0','arm':'baseline','turn':0,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':'FAIL'}
                if mode=='foreign':reply['arm']='sft'
                path=ex.path('0','baseline',0,'reply')
                if mode=='fifo':
                    import os
                    os.mkfifo(path)
                elif mode!='missing':fh.create(path,reply)
                sha=hashlib.sha256(Path(path).read_bytes()).hexdigest() if mode in ('wrong_sha','foreign') else 'a'*64
                if mode=='wrong_sha':sha='0'*64
                self.assertEqual(b.accept_reply(ex,'0','baseline',0,path,trusted_sha256=sha),'INVALID')
                with self.assertRaises((ValueError,FileExistsError)):b.repair_request(ex,batch,'0','baseline')
                with self.assertRaises(FileExistsError):b.accept_reply(ex,'0','baseline',0,path,trusted_sha256=sha)

    def test_large_bounded_80_record_batch_and_preflight(self):
        with tempfile.TemporaryDirectory() as root:
            ex,_=setup(root)
            rows=[{'id':str(i),'split':'train','before':'x'*2200,'instruction':'b','after':'c'} for i in range(2)]
            shots=paired.bind_shots(rows,['0','1'],fh.digest(rows))
            batch=b.plan(ex,shots)
            self.assertGreater(Path(root,'run.initial.json').stat().st_size,fh.LIMIT)
            admitted={}
            for task_id in ex.tasks:
                for arm in ('baseline','sft'):
                    def large(_,task):
                        result=action(task);result['operations'][0]['replacement']='z'*4000
                        return result
                    req=b.submit(ex,batch,task_id,arm,'ok',large)
                    decision={'request_sha256':fh.digest(req),'status':'PASS'}
                    fh.create(ex.path(task_id,arm,0,'decision'),decision)
                    admitted[(task_id,arm,0)]=decision
            with patch.object(fh,'BATCH_LIMIT',512):
                with self.assertRaisesRegex(ValueError,'oversized'): b.finish(ex,authorized=admitted)
                self.assertFalse(Path(root,'run.closed.json').exists())
            self.assertEqual(len(b.finish(ex,authorized=admitted)),80)
            out=Path(root,'run.custodian.json')
            self.assertGreater(out.stat().st_size,fh.LIMIT)
            self.assertEqual(sum(row['status']=='checked' for row in fh.read(out,limit=fh.BATCH_LIMIT)['results']),80)
            with self.assertRaisesRegex(ValueError,'oversized'):fh.read(out)

    def test_binding_and_prompt(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); batch=b.plan(ex,shots); t=ex.tasks["0"]
            expected=paired.canonical({"schema":"rust-action-v1","task":t,"train_examples":shots.shots})
            self.assertEqual(batch["requests"][0]["prompt"],expected)
            with self.assertRaises(ValueError): b.submit(ex,batch,"unknown","sft","",lambda _,t:action(t))
            altered={**batch,"requests":batch["requests"][:-1]}
            with self.assertRaises(ValueError): b.submit(ex,altered,"0","sft","",lambda _,t:action(t))
    def test_reply_repair_and_coverage(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); batch=b.plan(ex,shots)
            initial=b.submit(ex,batch,"0","baseline","ok",lambda _,t:action(t))
            def reply(req,status):
                return {"schema":1,"run":ex.run,"release_sha256":ex.trusted_sha,"summary_release_sha256":ex.summary_sha,"task_id":req["task_id"],"arm":req["arm"],"turn":req["turn"],"request_sha256":fh.digest(req),"action_sha256":req["action_sha256"],"status":status}
            p=ex.path("0","baseline",0,"reply"); fh.create(p,reply(initial,"FAIL"))
            self.assertEqual(b.accept_reply(ex,"0","baseline",0,p),"FAIL")
            with self.assertRaises(FileExistsError): b.accept_reply(ex,"0","baseline",0,p)
            repair=b.repair_request(ex,batch,"0","baseline")
            self.assertEqual(repair["prompt"],batch["requests"][0]["prompt"]+"\ncargo check failed")
            req=b.submit_repair(ex,"0","baseline","ok",lambda _,t:action(t))
            p=ex.path("0","baseline",1,"reply"); fh.create(p,reply(req,"PASS"))
            self.assertEqual(b.accept_reply(ex,"0","baseline",1,p),"PASS")
            other=b.submit(ex,batch,"0","sft","ok",lambda _,t:action(t))
            bad=reply(other,"PASS"); bad["arm"]="baseline"
            p=ex.path("0","sft",0,"reply"); fh.create(p,bad)
            self.assertEqual(b.accept_reply(ex,"0","sft",0,p),"INVALID")
            with self.assertRaises(ValueError): b.repair_request(ex,batch,"0","sft")
            results=b.finish(ex)
            self.assertEqual(len(results),80)
            self.assertEqual(sum(x["status"]=="checked" for x in results),1)
            self.assertEqual(results[0]["request"]["turn"],1)
            self.assertTrue(all("request" not in x for x in results if x["status"]!="checked"))
            with self.assertRaises(ValueError): b.finish(ex)
            with self.assertRaises(ValueError): b.submit(ex,batch,"1","sft","",lambda _,t:action(t))

if __name__ == "__main__": unittest.main()
