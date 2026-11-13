"""Local runtime wiring tests; model load, network and GPU are mocked/absent."""
import hashlib,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext
from baseline import coordinator,remote_capability as cap
from baseline.adapters import model_worker
from baseline.integrity_worker import MODEL_ROOT,TASK_ROOT
from metrics.harness import validate_permit_fd

class LocalRuntimeTest(unittest.TestCase):
    def test_reviewed_entry_uses_runtime_scope_and_forwards_comment(self):
        with patch('baseline.model_integrity.require_local_classpath') as cp, \
             patch('baseline.guard_context.coordinator',return_value=nullcontext()) as context, \
             patch('baseline.local_budget.require_budget',return_value=10), \
             patch.object(coordinator,'run_task',return_value={'status':'terminal'}) as run:
            budget=unittest.mock.Mock();budget.verify.return_value=(5,0)
            result=coordinator.run_reviewed_local_task('access','A','source','scratch',budget,'ledger','candidates',lst_classpath='cp',manifest_sha256='a'*64,comment_id=47)
        self.assertEqual(result['status'],'terminal');self.assertEqual(result['observed_inclusive_wall_seconds'],15);cp.assert_called_once_with('cp')
        context.assert_called_once_with(47,stage='runtime');self.assertEqual(run.call_args.kwargs['comment_id'],47)
    def test_gpu_permit_descriptor_is_fixed_and_scoped(self):
        read,write=os.pipe();os.close(write)
        try:
            executable=str(Path(__file__).resolve().parents[2]/'.agent-local/f01-t03/venv/bin/python')
            cmd=[executable,'-I','-S','-B',str(Path(__file__).resolve().parents[2]/'baseline/local_bootstrap.py'),'request','access','A',str(read)]
            validate_permit_fd(cmd,'initial','model',True,read,None)
            validate_permit_fd([*cmd,'a'*64],'initial','model',True,read,None)
            with self.assertRaises(ValueError):validate_permit_fd([*cmd,'bad-nonce'],'initial','model',True,read,None)
            for index,value in ((0,sys.executable),(6,'private'),(7,'C')):
                bad=list(cmd);bad[index]=value
                with self.subTest(index=index),self.assertRaises(ValueError):validate_permit_fd(bad,'initial','model',True,read,None)
        finally:os.close(read)
    def test_model_worker_requires_bound_runtime_capability_without_loading_model(self):
        TASK_ROOT.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TASK_ROOT) as d:
            root=Path(d);request=root/'request.json';scratch=root/'scratch';scratch.mkdir()
            value={'model_path':str(MODEL_ROOT),'messages':[],'output_path':str(scratch/'output'),'metrics_path':str(scratch/'receipt'),
                   'scratch_path':str(scratch),'max_tokens':1024,'max_input_tokens':4096,'seed':42}
            request.write_text(json.dumps(value));digest=hashlib.sha256(request.read_bytes()).hexdigest()
            with patch.object(cap,'ROOT',root/'authority'):
                cap.bootstrap()
                with patch.object(cap,'capture',return_value={'snapshot':{'local_head':'a'*40}}):
                    permit=cap.issue(1,role='local_model',task='access',arm='A',request_sha256=digest,stage='runtime')
                args=['worker',str(request),'access','A',str(permit),'b'*64]
                with patch.object(sys,'argv',args),patch('baseline.remote_worker._clean_head',return_value='a'*40), \
                     patch.dict(os.environ,{},clear=False),patch('baseline.adapters.model.run') as load:
                    model_worker.main()
                load.assert_called_once();self.assertEqual(load.call_args.kwargs['receipt_nonce'],'b'*64)
                with patch.object(cap,'capture',return_value={'snapshot':{'local_head':'a'*40}}):
                    wrong=cap.issue(1,role='visible_test',task='access',arm='A',request_sha256=digest,stage='runtime')
                with patch.object(sys,'argv',['worker',str(request),'access','A',str(wrong),'b'*64]), \
                     patch('baseline.remote_worker._clean_head',return_value='a'*40),patch('baseline.adapters.model.run') as load:
                    with self.assertRaises(ValueError):model_worker.main()
                load.assert_not_called()

if __name__=='__main__':unittest.main()
