import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from baseline import remote_capability as cap

class CapabilityTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)/'authority'
        self.patcher=patch.object(cap,'ROOT',self.root);self.patcher.start();cap.bootstrap()
    def tearDown(self):self.patcher.stop();self.tmp.cleanup()
    def issue_bytes(self):
        with patch.object(cap,'capture',return_value={'snapshot':{'local_head':'a'*40}}) as capture:
            fd=cap.issue(9,role='remote_model',task='access',arm='A',request_sha256='b'*64)
            try:data=os.read(fd,8193)
            finally:os.close(fd)
        capture.assert_called_once_with(9,stage='remote')
        return data
    def consume(self,data,**change):
        args=dict(head='a'*40,role='remote_model',task='access',arm='A',request_sha256='b'*64);args.update(change)
        r,w=os.pipe();os.write(w,data);os.close(w)
        try:return cap.consume(r,**args)
        finally:os.close(r)
    def test_scope_signature_and_replay(self):
        data=self.issue_bytes()
        with self.assertRaises(ValueError):self.consume(data,arm='B')
        corrupted=data.replace(b'"access"',b'"planner"')
        with self.assertRaises(ValueError):self.consume(corrupted)
        self.assertTrue(self.consume(data))
        with self.assertRaises(ValueError):self.consume(data)
    def test_missing_evidence_or_replay_database_fails_closed(self):
        with patch.object(cap,'capture',side_effect=ValueError('unreviewed')):
            with self.assertRaises(ValueError):cap.issue(1,role='remote_model',task='access',arm='A',request_sha256='b'*64)
        data=self.issue_bytes();(self.root/'used.sqlite').unlink()
        with self.assertRaises(RuntimeError):self.consume(data)
        with self.assertRaises(RuntimeError):cap.issue(1,role='remote_model',task='access',arm='A',request_sha256='b'*64)
    def test_expired_and_wrong_request_are_rejected(self):
        with patch.object(cap.time,'monotonic',return_value=100): data=self.issue_bytes()
        with patch.object(cap.time,'monotonic',return_value=161):
            with self.assertRaises(ValueError):self.consume(data)
        with patch.object(cap.time,'monotonic',return_value=101):
            with self.assertRaises(ValueError):self.consume(data,request_sha256='c'*64)
            self.assertTrue(self.consume(data))
    def test_authority_is_not_recreated(self):
        with self.assertRaises(FileExistsError):cap.bootstrap()

if __name__=='__main__':unittest.main()

class LocalStageCapabilityTest(CapabilityTest):
    def test_runtime_permit_cannot_be_used_for_remote_or_vice_versa(self):
        with patch.object(cap,'capture',return_value={'snapshot':{'local_head':'a'*40}}) as capture:
            fd=cap.issue(9,role='visible_test',task='access',arm='A',request_sha256='b'*64,stage='runtime')
            try:data=os.read(fd,8193)
            finally:os.close(fd)
        capture.assert_called_once_with(9,stage='runtime')
        with self.assertRaises(ValueError):self.consume(data,role='visible_test',stage='remote')
        self.assertTrue(self.consume(data,role='visible_test',stage='runtime'))
        with self.assertRaises(ValueError):cap.issue(9,role='remote_model',task='access',arm='A',request_sha256='b'*64,stage='runtime')
