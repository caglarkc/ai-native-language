import hashlib,json,tempfile,unittest,subprocess,sys,select
from pathlib import Path
import paired, file_handoff as fh, offline_handoff as h, batch_stage as stage
from test_batch_stage import setup,action
class Generator:
    def __init__(self): self.prompts=[]
    def generate(self,prompt,**kw):
        self.prompts.append(prompt)
        return paired.canonical(action(json.loads(prompt.removesuffix('\ncargo check failed'))['task']))
class Tests(unittest.TestCase):
    def test_two_ends(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); local=h.LocalEnd(ex,shots); gen=Generator(); model=h.ModelEnd(gen,expected_run="run")
            a=local.initial('0','baseline'); b=local.initial('0','sft')
            self.assertEqual(a['prompt'],b['prompt'])
            first=model.generate(a,trusted_projection_sha256=fh.digest(a))
            with self.assertRaises(ValueError): model.generate(a,trusted_projection_sha256=fh.digest(a))
            req=local.submit(a,first,trusted_result_sha256=fh.digest(first)); other=model.generate(b,trusted_projection_sha256=fh.digest(b));local.submit(b,other,trusted_result_sha256=fh.digest(other))
            self.assertEqual(gen.prompts[0],gen.prompts[1])
            reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,'task_id':'0','arm':'baseline','turn':0,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':'FAIL'}
            outcome={'schema':1,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'check':'FAIL','behavior':'NOT_RUN'}
            digest=local.prepare_checked_reply('0','baseline',0,outcome,trusted_outcome_sha256=fh.digest(outcome))
            self.assertEqual(local.reply('0','baseline',0,trusted_sha256=digest),'FAIL')
            with self.assertRaises((ValueError,FileExistsError)):local.reply('0','baseline',0,trusted_sha256='0'*64)
            repair,permit=local.repair('0','baseline')
            with self.assertRaises(ValueError):model.generate(repair,trusted_projection_sha256=fh.digest(repair))
            bad={**permit,'turn':False}
            with self.assertRaises(ValueError):model.generate(repair,trusted_projection_sha256=fh.digest(repair),permit=bad,trusted_permit_sha256=fh.digest(bad))
            bad={**permit,'arm':'sft'}
            with self.assertRaises(ValueError):model.generate(repair,trusted_projection_sha256=fh.digest(repair),permit=bad,trusted_permit_sha256=fh.digest(bad))
            with self.assertRaises(FileExistsError):local.repair('0','baseline')
            out=model.generate(repair,trusted_projection_sha256=fh.digest(repair),permit=permit,trusted_permit_sha256=fh.digest(permit));req=local.submit(repair,out,trusted_result_sha256=fh.digest(out))
            reply.update(turn=1,request_sha256=fh.digest(req),action_sha256=req['action_sha256'],status='PASS')
            outcome={'schema':1,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'check':'PASS','behavior':'NOT_RUN'}
            digest=local.prepare_checked_reply('0','baseline',1,outcome,trusted_outcome_sha256=fh.digest(outcome))
            self.assertEqual(local.reply('0','baseline',1,trusted_sha256=digest),'PASS')
            results=local.finish();self.assertEqual(len(results),80);self.assertEqual(sum(r['status']=='checked' for r in results),1)
            with self.assertRaises(ValueError):local.initial('1','sft')
    def test_negative(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); local=h.LocalEnd(ex,shots); model=h.ModelEnd(Generator(),expected_run="run"); a=local.initial('0','baseline')
            for bad in ({**a,'secret':'x'}, {**a,'task_id':'1'}, {**a,'arm':'sft'}, {**a,'turn':1}):
                with self.assertRaises(ValueError):model.generate(bad,trusted_projection_sha256=fh.digest(a))
            with self.assertRaises(ValueError):h.ModelEnd(Generator(),expected_run='other').generate(a,trusted_projection_sha256=fh.digest(a))
            with self.assertRaises(FileExistsError):local.initial('0','baseline')
            out=model.generate(a,trusted_projection_sha256=fh.digest(a))
            with self.assertRaises(ValueError): local.submit(a,out,trusted_result_sha256='0'*64)
            for bad in ({**out,'path':'x'}, {**out,'projection_sha256':'0'*64}):
                with self.assertRaises(ValueError):local.submit(a,bad,trusted_result_sha256=fh.digest(bad))
            out['manifest']['fixture_id']='1';self.assertIsNone(local.submit(a,out,trusted_result_sha256=fh.digest(out)))
            with self.assertRaises(FileExistsError):local.submit(a,out,trusted_result_sha256=fh.digest(out))
            with self.assertRaises((ValueError,FileNotFoundError)):local.repair('0','baseline')
            self.assertTrue(all(r['status']=='missing_or_failed' for r in local.finish()))
    def test_bad_shots_and_manifest_limits(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); local=h.LocalEnd(ex,shots); a=local.initial('0','baseline')
            doc=json.loads(a['prompt']);doc['train_examples'][0].append('secret');bad={**a,'prompt':paired.canonical(doc)}
            with self.assertRaises(ValueError):h.ModelEnd(Generator(),expected_run='run').generate(bad,trusted_projection_sha256=fh.digest(bad))
            class Big(Generator):
                def generate(self,prompt,**kw):
                    item=action(json.loads(prompt)['task']);item['operations'][0]['replacement']='x'*40000
                    return paired.canonical(item)
            with self.assertRaises(ValueError):h.ModelEnd(Big(),expected_run='run').generate(a,trusted_projection_sha256=fh.digest(a))

    def test_pending_permit_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); local=h.LocalEnd(ex,shots); model=h.ModelEnd(Generator(),expected_run='run')
            a=local.initial('0','baseline'); out=model.generate(a,trusted_projection_sha256=fh.digest(a))
            req=local.submit(a,out,trusted_result_sha256=fh.digest(out))
            reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,'task_id':'0','arm':'baseline','turn':0,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':'FAIL'}
            path=ex.path('0','baseline',0,'reply');fh.create(path,reply)
            local.reply('0','baseline',0,trusted_sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest())
            p=h._projection(stage.repair_request(ex,local.batch,'0','baseline'))
            result={'schema':1,'projection_sha256':fh.digest(p),'manifest':out['manifest']}
            with self.assertRaises(FileNotFoundError):local.submit(p,result,trusted_result_sha256=fh.digest(result))

    def test_task_limit(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); local=h.LocalEnd(ex,shots); model=h.ModelEnd(Generator(),expected_run='run')
            for task in ex.tasks:
                p=local.initial(task,'baseline');model.generate(p,trusted_projection_sha256=fh.digest(p))
            p=local.initial('0','sft');doc=json.loads(p['prompt']);doc['task']['id']='new';p.update(task_id='new',prompt=paired.canonical(doc))
            with self.assertRaises(ValueError):model.generate(p,trusted_projection_sha256=fh.digest(p))

    def test_outcome_forgery_reserves_without_reply(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root);local=h.LocalEnd(ex,shots);model=h.ModelEnd(Generator(),expected_run='run')
            p=local.initial('0','baseline');out=model.generate(p,trusted_projection_sha256=fh.digest(p))
            req=local.submit(p,out,trusted_result_sha256=fh.digest(out))
            outcome={'schema':1,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'check':'FAIL','behavior':'NOT_RUN'}
            with self.assertRaises(ValueError):local.prepare_checked_reply('0','baseline',0,outcome,trusted_outcome_sha256='0'*64)
            path=ex.path('0','baseline',0,'reply');self.assertFalse(Path(path).exists())
            reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,'task_id':'0','arm':'baseline','turn':0,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':'FAIL'}
            fh.create(path,reply)
            with self.assertRaises((ValueError,FileNotFoundError)):local.reply('0','baseline',0,trusted_sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest())
            with self.assertRaises(FileExistsError):local.prepare_checked_reply('0','baseline',0,outcome,trusted_outcome_sha256=fh.digest(outcome))

    def test_two_process_canonical_data_handoff(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root);local=h.LocalEnd(ex,shots)
            child=subprocess.Popen([sys.executable,'-I','-B',str(Path(__file__).with_name('offline_fixture_child.py'))],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            def call(p,permit=None):
                envelope={'projection':p,'projection_sha256':fh.digest(p)}
                if permit is not None:envelope.update(permit=permit,permit_sha256=fh.digest(permit))
                child.stdin.write(paired.canonical(envelope)+'\n');child.stdin.flush()
                if not select.select([child.stdout],[],[],5)[0]: raise TimeoutError('fixture reply timeout')
                result=json.loads(child.stdout.readline())
                return local.submit(p,result['result'],trusted_result_sha256=result['result_sha256'])
            try:
                a=local.initial('0','baseline');b=local.initial('0','sft');self.assertEqual(a['prompt'],b['prompt'])
                first=call(a);call(b)
                outcome={'schema':1,'request_sha256':fh.digest(first),'action_sha256':first['action_sha256'],'check':'FAIL','behavior':'NOT_RUN'}
                reply_sha=local.prepare_checked_reply('0','baseline',0,outcome,trusted_outcome_sha256=fh.digest(outcome))
                self.assertEqual(local.reply('0','baseline',0,trusted_sha256=reply_sha),'FAIL')
                repair,permit=local.repair('0','baseline');second=call(repair,permit)
                outcome={'schema':1,'request_sha256':fh.digest(second),'action_sha256':second['action_sha256'],'check':'PASS','behavior':'NOT_RUN'}
                reply_sha=local.prepare_checked_reply('0','baseline',1,outcome,trusted_outcome_sha256=fh.digest(outcome))
                self.assertEqual(local.reply('0','baseline',1,trusted_sha256=reply_sha),'PASS')
                rows=local.finish();self.assertEqual(len(rows),80);self.assertEqual(sum(r['status']=='checked' for r in rows),1);self.assertEqual(sum(r['status']=='missing_or_failed' for r in rows),79)
            finally:
                child.stdin.close()
                try: code=child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill();child.wait(timeout=5);raise
                child.stdout.close();child.stderr.close();self.assertEqual(code,0)

    def test_bad_reply(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); local=h.LocalEnd(ex,shots); model=h.ModelEnd(Generator(),expected_run="run"); a=local.initial('0','baseline')
            out=model.generate(a,trusted_projection_sha256=fh.digest(a));req=local.submit(a,out,trusted_result_sha256=fh.digest(out))
            reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,'task_id':'0','arm':'baseline','turn':0,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':'FAIL'}
            path=ex.path('0','baseline',0,'reply');fh.create(path,reply)
            self.assertEqual(local.reply('0','baseline',0,trusted_sha256='0'*64),'INVALID')
            with self.assertRaises(ValueError):local.repair('0','baseline')
if __name__=='__main__':unittest.main()
