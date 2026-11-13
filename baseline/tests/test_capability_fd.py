"""Descriptor transport tests only; no permit issuance or guard opening."""
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from baseline.budget import GlobalBudget
from baseline.tests.test_budget import manifest
from metrics.harness import Ledger,initialize_authority,validate_capability_fd

ROOT=Path(__file__).resolve().parents[2]
class CapabilityFdTest(unittest.TestCase):
    def test_only_scoped_read_pipe_is_accepted(self):
        read_fd,write_fd=os.pipe()
        try:
            cmd=[sys.executable,'-m','baseline.sandbox.check_worker','request','receipt','nonce',str(read_fd)]
            validate_capability_fd(cmd,'tool','visible_test',False,read_fd)
            write_cmd=[*cmd[:-1],str(write_fd)]
            for command,kind,component,gpu,fd in ((write_cmd,'tool','visible_test',False,write_fd),(cmd,'repair','visible_test',False,read_fd),
                (cmd,'tool','other',False,read_fd),(cmd,'tool','visible_test',True,read_fd),([sys.executable,'-c','pass'],'tool','visible_test',False,read_fd),
                (cmd,'tool','visible_test',False,True)):
                with self.subTest(fd=fd,kind=kind,component=component),self.assertRaises(ValueError):validate_capability_fd(command,kind,component,gpu,fd)
        finally:os.close(read_fd);os.close(write_fd)
    def test_budget_watchdog_passes_only_selected_descriptor(self):
        task=ROOT/'.agent-local/f03-t04';task.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=task) as d:
            root=Path(d);auth=root/'authority';initialize_authority(auth)
            budget=GlobalBudget(auth,'budget-test',create=True,wall_limit=30,gpu_limit=10)
            ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),authority_root=auth)
            read_fd,write_fd=os.pipe();hidden=os.open(root/'hidden',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            high=fcntl.fcntl(hidden,fcntl.F_DUPFD,200);os.close(hidden);os.set_inheritable(high,True)
            out=root/'result.json'
            script='''import json,os,sys
fd,hidden,out=int(sys.argv[1]),int(sys.argv[2]),sys.argv[3]
try: os.fstat(hidden); hidden_open=True
except OSError: hidden_open=False
with open(out,'w') as f:json.dump({'payload':os.read(fd,100).decode(),'hidden_open':hidden_open},f)
'''
            try:
                os.write(write_fd,b'canary');os.close(write_fd);write_fd=None
                cmd=[sys.executable,'-c',script,str(read_fd),str(high),str(out)]
                with patch('metrics.harness._capability_command_allowed',return_value=True):
                    result=budget.run(ledger,cmd,task='access',arm='A',kind='tool',component='visible_test',capability_fd=read_fd)
                self.assertEqual(result['status'],'completed');self.assertEqual(result['global_status'],'completed')
                self.assertEqual(json.loads(out.read_text()),{'payload':'canary','hidden_open':False})
                self.assertEqual(ledger.totals()['tools'],1)
                self.assertEqual(os.read(read_fd,100),b'')
                # Transport alone is not a permit: production worker still rejects it.
                receipt=root/'receipt';request=root/'request';request.write_text('{}')
                fixed=[sys.executable,'-m','baseline.sandbox.check_worker',str(request),str(receipt),'a'*64,str(read_fd)]
                closed=budget.run(ledger,fixed,task='access',arm='A',kind='tool',component='visible_test',capability_fd=read_fd)
                self.assertEqual(closed['status'],'failed');self.assertFalse(receipt.exists())
                self.assertEqual(ledger.totals()['tools'],2)
            finally:
                os.close(read_fd);os.close(high)
                if write_fd is not None:os.close(write_fd)
                ledger.close();budget.close()
