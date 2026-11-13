import os
import unittest
from unittest.mock import Mock,patch
from baseline import remote_coordinator,remote_submit,remote_worker

class RemoteGpuPolicyTest(unittest.TestCase):
    def test_unknown_remote_gpu_limit_denies_before_key_or_network(self):
        key=Mock(side_effect=AssertionError('key requested'))
        with patch.dict(os.environ,{'F03_ALLOW':'1','ALLOW_GPU':'1'}):
            with self.assertRaises(RuntimeError):
                remote_coordinator.run_task('access','A','/x','/y',None,None,key,lst_classpath='x',comment_id=1)
            key.assert_not_called()
            with self.assertRaises(RuntimeError):
                remote_submit.submit('access','A','/x',[],'/x',None,None,3,comment_id=1)
            opener=Mock(side_effect=AssertionError('network called'))
            with self.assertRaises((RuntimeError,ValueError)):
                remote_worker.exchange('access','A','/x','/x','/x',3,4,opener=opener)
            opener.assert_not_called()

    def test_internal_entries_deny_even_in_authorized_context(self):
        key=Mock(side_effect=AssertionError('key requested'))
        opener=Mock(side_effect=AssertionError('network called'))
        read_fd,write_fd=os.pipe();os.write(write_fd,b'unit-secret-12345678');os.close(write_fd)
        try:
            with patch('baseline.sandbox.guard.require_ready'),patch('baseline.review_guard.require_reviewed'), \
                 patch.object(remote_coordinator,'prepare') as prepare:
                with self.assertRaises(RuntimeError):
                    remote_coordinator._run_task('access','A','/x','/y',None,None,key,lst_classpath='x',comment_id=1)
                key.assert_not_called();prepare.assert_not_called()
                with self.assertRaises(RuntimeError):
                    remote_worker._exchange('access','A','/x','/x','/x',read_fd,expected_sha256='a'*64,opener=opener)
                opener.assert_not_called()
                self.assertEqual(os.read(read_fd,100),b'unit-secret-12345678')
        finally:os.close(read_fd)

    def test_only_reviewed_exact_decision_allows_scoped_policy(self):
        import tempfile
        from pathlib import Path
        from baseline import remote_gpu_policy as policy
        from prototype import provider
        with patch('baseline.guard_context.remote_model_authorized',return_value=True):
            policy.require_supported()
            with patch.object(provider,'NVIDIA_MODEL','other'):
                with self.assertRaises(RuntimeError):policy.require_supported()
            with tempfile.TemporaryDirectory() as d:
                changed=Path(d)/'decision';changed.write_text('tampered')
                with patch.object(policy,'DECISION',changed):
                    with self.assertRaises(RuntimeError):policy.require_supported()
        with patch('baseline.guard_context.remote_model_authorized',return_value=False),patch.dict(os.environ,{'F03_ALLOW':'1'}):
            with self.assertRaises(RuntimeError):policy.require_supported()

if __name__=='__main__':unittest.main()
