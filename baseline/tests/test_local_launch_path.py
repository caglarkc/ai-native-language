"""Synthetic launch checks: no MLX, model inference or actual GPU work."""
import hashlib,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from baseline.budget import GlobalBudget,_require_gpu_permit
from baseline.tests.test_budget import manifest
from metrics.harness import Ledger,initialize_authority,validate_permit_fd
ROOT=Path(__file__).resolve().parents[2]

class LocalLaunchPathTest(unittest.TestCase):
    def test_actual_scope_validator_accepts_fixed_schema_and_rejects_mutations(self):
        r,w=os.pipe()
        try:
            cmd=[str(ROOT/'.agent-local/f01-t03/venv/bin/python'),'-I','-S','-B',str(ROOT/'baseline/local_bootstrap.py'),'/absolute/request','access','A',str(r)]
            _require_gpu_permit(cmd,'access','A',r,'initial','model')
            cases=[(cmd,'names','A',r,'initial','model'),(cmd,'access','B',r,'initial','model'),
                   (cmd,'access','A',w,'initial','model'),(cmd,'access','A',None,'initial','model'),
                   (cmd,'access','A',r,'tool','model'),(cmd,'access','A',r,'initial','other'),
                   ([*cmd,'a'*64],'access','A',r,'initial','model'),
                   ([*cmd,'bad'],'access','A',r,'initial','model')]
            for args in cases:
                with self.subTest(args=args),self.assertRaises(ValueError):_require_gpu_permit(*args)
            for idx,value in ((0,sys.executable),(1,'-m'),(4,'/tmp/fake'),(6,'private'),(7,'C'),(8,str(w))):
                bad=cmd.copy();bad[idx]=value
                with self.subTest(index=idx),self.assertRaises(ValueError):_require_gpu_permit(bad,'access','A',r,'initial','model')
        finally:os.close(r);os.close(w)

    def test_budget_ledger_watchdog_with_synthetic_worker(self):
        """Actual initial validators, FD transport and accounting; fake worker and ticket."""
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d);auth=root/'authority';initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),authority_root=auth)
            request=root/'request.json';output=root/'out';receipt=root/'receipt'
            request.write_text(json.dumps({'metrics_path':str(receipt),'output_path':str(output),'model_path':str(ROOT/'.agent-local/f03-t04/model-9b'),'seed':42,'max_tokens':1024,'max_input_tokens':4096}))
            digest=hashlib.sha256(request.read_bytes()).hexdigest();read,write=os.pipe()
            os.write(write,b'synthetic-permit');os.close(write)
            fake=root/'fake_worker.py'
            fake.write_text('''import hashlib,json,os,sys\nrequest,task,arm,fd,nonce=sys.argv[1:]\nassert task=="access" and arm=="A" and os.read(int(fd),100)==b"synthetic-permit"\nr=json.load(open(request));data=b"synthetic output"\nopen(r["output_path"],"wb").write(data)\njson.dump({"status":"completed","synchronization_confirmed":True,"receipt_nonce":nonce,"worker_pid":os.getpid(),"output_sha256":hashlib.sha256(data).hexdigest()},open(r["metrics_path"],"w"))\n''')
            cmd=[str(ROOT/'.agent-local/f01-t03/venv/bin/python'),'-I','-S','-B',str(ROOT/'baseline/local_bootstrap.py'),str(request),'access','A',str(read)]
            real=ledger.run
            def substitute_after_real_validation(command,**kwargs):
                validate_permit_fd(command,kwargs['kind'],kwargs['component'],kwargs['gpu'],kwargs['permit_fd'],None)
                replacement=command.copy();replacement[4]=str(fake)
                # The fake script is deliberately not a production-authorized worker.
                with patch('metrics.harness.validate_permit_fd'):
                    return real(replacement,**kwargs)
            try:
                with patch('baseline.launch_guard.verify_ticket'),patch.object(ledger,'run',side_effect=substitute_after_real_validation):
                    result=budget.run(ledger,cmd,task='access',arm='A',kind='initial',component='model',gpu=True,
                                      gpu_receipt=receipt,gpu_output=output,gpu_request_sha256=digest,gpu_integrity_ticket={'synthetic':True},permit_fd=read)
                self.assertEqual(result['status'],'completed');self.assertEqual(result['global_status'],'completed')
                self.assertEqual(output.read_bytes(),b'synthetic output');self.assertGreater(result['global_gpu_process_wall_upper_seconds'],0)
            finally:os.close(read);ledger.close();budget.close()

    def test_real_bootstrap_fails_closed_without_authorized_permit(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.agent-local/f03-t04') as d:
            root=Path(d);auth=root/'authority';initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=15)
            ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),authority_root=auth)
            request=root/'request.json';output=root/'out';receipt=root/'receipt'
            request.write_text(json.dumps({'metrics_path':str(receipt),'output_path':str(output),'model_path':str(ROOT/'.agent-local/f03-t04/model-9b'),'seed':42,'max_tokens':1024,'max_input_tokens':4096}))
            digest=hashlib.sha256(request.read_bytes()).hexdigest();read,write=os.pipe()
            os.write(write,b'invalid-permit');os.close(write)
            cmd=[str(ROOT/'.agent-local/f01-t03/venv/bin/python'),'-I','-S','-B',str(ROOT/'baseline/local_bootstrap.py'),str(request),'access','A',str(read)]
            try:
                with patch('baseline.launch_guard.verify_ticket'):
                    result=budget.run(ledger,cmd,task='access',arm='A',kind='initial',component='model',gpu=True,
                                      gpu_receipt=receipt,gpu_output=output,gpu_request_sha256=digest,gpu_integrity_ticket={'synthetic':True},permit_fd=read)
                self.assertIsInstance(result['child_pid'],int);self.assertEqual(result['status'],'failed')
                self.assertEqual(result['global_status'],'interrupted');self.assertFalse(output.exists());self.assertFalse(receipt.exists())
                with self.assertRaisesRegex(RuntimeError,'unresolved reservation'):budget.verify()
            finally:os.close(read);ledger.close();budget.close()
