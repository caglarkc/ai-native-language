import hashlib,json,tempfile,unittest
from pathlib import Path
import paired, file_handoff as fh, offline_handoff as h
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
            req=local.submit(a,first);local.submit(b,model.generate(b,trusted_projection_sha256=fh.digest(b)))
            self.assertEqual(gen.prompts[0],gen.prompts[1])
            reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,'task_id':'0','arm':'baseline','turn':0,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':'FAIL'}
            path=ex.path('0','baseline',0,'reply');fh.create(path,reply)
            self.assertEqual(local.reply('0','baseline',0,trusted_sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest()),'FAIL')
            with self.assertRaises(FileExistsError):local.reply('0','baseline',0,trusted_sha256='0'*64)
            repair,permit=local.repair('0','baseline')
            with self.assertRaises(ValueError):model.generate(repair,trusted_projection_sha256=fh.digest(repair))
            bad={**permit,'arm':'sft'}
            with self.assertRaises(ValueError):model.generate(repair,trusted_projection_sha256=fh.digest(repair),permit=bad,trusted_permit_sha256=fh.digest(bad))
            with self.assertRaises(FileExistsError):local.repair('0','baseline')
            req=local.submit(repair,model.generate(repair,trusted_projection_sha256=fh.digest(repair),permit=permit,trusted_permit_sha256=fh.digest(permit)))
            reply.update(turn=1,request_sha256=fh.digest(req),action_sha256=req['action_sha256'],status='PASS')
            path=ex.path('0','baseline',1,'reply');fh.create(path,reply)
            self.assertEqual(local.reply('0','baseline',1,trusted_sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest()),'PASS')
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
            for bad in ({**out,'path':'x'}, {**out,'projection_sha256':'0'*64}):
                with self.assertRaises(ValueError):local.submit(a,bad)
            out['manifest']['fixture_id']='1';self.assertIsNone(local.submit(a,out))
            with self.assertRaises(FileExistsError):local.submit(a,out)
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

    def test_bad_reply(self):
        with tempfile.TemporaryDirectory() as root:
            ex,shots=setup(root); local=h.LocalEnd(ex,shots); model=h.ModelEnd(Generator(),expected_run="run"); a=local.initial('0','baseline')
            req=local.submit(a,model.generate(a,trusted_projection_sha256=fh.digest(a)))
            reply={'schema':1,'run':ex.run,'release_sha256':ex.trusted_sha,'summary_release_sha256':ex.summary_sha,'task_id':'0','arm':'baseline','turn':0,'request_sha256':fh.digest(req),'action_sha256':req['action_sha256'],'status':'FAIL'}
            path=ex.path('0','baseline',0,'reply');fh.create(path,reply)
            self.assertEqual(local.reply('0','baseline',0,trusted_sha256='0'*64),'INVALID')
            with self.assertRaises(ValueError):local.repair('0','baseline')
if __name__=='__main__':unittest.main()
