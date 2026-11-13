"""Synthetic receipt and accounting integration; production guard stays shut."""
import base64
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from baseline.budget import GlobalBudget
from baseline.oracles.controller import CASES
from baseline.sandbox import checks,check_worker
from baseline.sandbox.profile import ROOT,TASK_ROOT
from baseline.tests.test_budget import manifest
from metrics.harness import Ledger,initialize_authority


def observed(program,args,*unused,**kwargs):
    output=b''
    if program=='java' and args[2]=='Launcher':
        nonce,case=args[3:]
        output=(nonce+':'+case+':').encode()+base64.b64encode(CASES['access'][case].encode())+b'\n'
    return {'status':'completed','exit_code':0,'stdout':output,'stderr':b'',
            'wall_seconds':.1,'rss_samples':1,'peak_direct_child_rss_bytes':100,'native_memory_hard_limit':None}


class ChecksTest(unittest.TestCase):
    def setUp(self):
        TASK_ROOT.mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=TASK_ROOT);self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name); self.root=root
        self.candidate=root/'candidate';shutil.copytree(ROOT/'baseline/dev/access',self.candidate)
        self.scratch=root/'scratch';self.scratch.mkdir()
        self.auth=root/'authority';initialize_authority(self.auth)
        self.budget=GlobalBudget(self.auth,'budget-test',create=True,wall_limit=60,gpu_limit=10);self.addCleanup(self.budget.close)
        self.ledger=Ledger(root/'ledger.sqlite',manifest('access','A'),authority_root=self.auth);self.addCleanup(self.ledger.close)
    def test_separate_budgeted_phases_and_private_oracle(self):
        calls=[]
        def run(ledger,cmd,**kw):
            calls.append(kw)
            check_worker.execute(*cmd[-3:])
            return {'status':'completed','global_status':'completed','child_pid':os.getpid()}
        with patch('baseline.sandbox.checks.require_ready'),patch('baseline.sandbox.check_worker.observe',side_effect=observed),patch.object(self.budget,'run',side_effect=run):
            self.assertEqual(checks.run_visible('access',self.candidate,self.scratch,self.budget,self.ledger),{'status':'pass','detail':''})
            self.assertEqual(checks.run_oracle('access',self.candidate,self.scratch,self.budget,self.ledger),{'passed':True})
        self.assertEqual(len(calls),19)
        self.assertEqual([x['component'] for x in calls].count('visible_test'),2)
        self.assertEqual([x['component'] for x in calls].count('oracle'),17)
    def test_real_budget_records_closed_guard_failure(self):
        with patch('baseline.sandbox.checks.require_ready'):
            with self.assertRaisesRegex(RuntimeError,'observer process or accounting failed'):
                checks.run_visible('access',self.candidate,self.scratch,self.budget,self.ledger)
        self.assertEqual(self.ledger.totals()['tools'],1)
        self.assertEqual(self.budget.db.execute('select status from reservations').fetchone()[0],'failed')
    def test_receipt_status_exit_mismatch_stops_visible_before_test(self):
        for status,code in (('completed',1),('completed',True),('failed',0),('failed',False),('failed',None),('interrupted',-9),('rss_limit',-9),('output_limit',-9),('unknown',0),('missing',0)):
            calls=[]
            def invalid(program,args,*rest,**kwargs):
                calls.append(program);result=observed(program,args,*rest,**kwargs)
                result.update(status=status,exit_code=code)
                if status=='missing': del result['exit_code']
                return result
            def run(ledger,cmd,**kw):
                check_worker.execute(*cmd[-3:]);return {'status':'completed','global_status':'completed','child_pid':os.getpid()}
            with self.subTest(status=status,code=code),patch('baseline.sandbox.checks.require_ready'),patch('baseline.sandbox.check_worker.observe',side_effect=invalid),patch.object(self.budget,'run',side_effect=run):
                with self.assertRaisesRegex(RuntimeError,'invalid observer receipt'):
                    checks.run_visible('access',self.candidate,self.scratch,self.budget,self.ledger)
                self.assertEqual(calls,['javac'])
    def test_failed_zero_oracle_receipt_cannot_pass(self):
        calls=[]
        def invalid(program,args,*rest,**kwargs):
            calls.append(program);result=observed(program,args,*rest,**kwargs)
            if program=='java': result.update(status='failed',exit_code=0)
            return result
        def run(ledger,cmd,**kw):
            check_worker.execute(*cmd[-3:]);return {'status':'completed','global_status':'completed','child_pid':os.getpid()}
        with patch('baseline.sandbox.checks.require_ready'),patch('baseline.sandbox.check_worker.observe',side_effect=invalid),patch.object(self.budget,'run',side_effect=run):
            with self.assertRaisesRegex(RuntimeError,'invalid observer receipt'):
                checks.run_oracle('access',self.candidate,self.scratch,self.budget,self.ledger)
        self.assertEqual(calls,['javac','java'])
    def test_consistent_failure_and_timeout_do_not_pass(self):
        def run(ledger,cmd,**kw):
            check_worker.execute(*cmd[-3:]);return {'status':'completed','global_status':'completed','child_pid':os.getpid()}
        for status,code,expected in (('failed',1,'compile_failure'),('timeout',-9,'timeout')):
            def stopped(program,args,*rest,**kwargs):
                result=observed(program,args,*rest,**kwargs);result.update(status=status,exit_code=code);return result
            with self.subTest(status=status),patch('baseline.sandbox.checks.require_ready'),patch('baseline.sandbox.check_worker.observe',side_effect=stopped),patch.object(self.budget,'run',side_effect=run):
                self.assertEqual(checks.run_visible('access',self.candidate,self.scratch,self.budget,self.ledger)['status'],expected)
                self.assertEqual(checks.run_oracle('access',self.candidate,self.scratch,self.budget,self.ledger),{'passed':False})
    def test_missing_or_bad_receipt_fails_closed(self):
        def fake(ledger,cmd,**kw): return {'status':'completed','global_status':'completed','child_pid':os.getpid()}
        with patch('baseline.sandbox.checks.require_ready'),patch.object(self.budget,'run',side_effect=fake):
            with self.assertRaisesRegex(RuntimeError,'invalid observer receipt'):
                checks.run_visible('access',self.candidate,self.scratch,self.budget,self.ledger)
        def forged(ledger,cmd,**kw):
            check_worker.execute(*cmd[-3:])
            receipt=Path(cmd[-2]);data=json.loads(receipt.read_text());data['worker_pid']+=1
            receipt.write_text(json.dumps(data))
            return {'status':'completed','global_status':'completed','child_pid':os.getpid()}
        with patch('baseline.sandbox.checks.require_ready'),patch('baseline.sandbox.check_worker.observe',side_effect=observed),patch.object(self.budget,'run',side_effect=forged):
            with self.assertRaisesRegex(RuntimeError,'invalid observer receipt'):
                checks.run_visible('access',self.candidate,self.scratch,self.budget,self.ledger)
