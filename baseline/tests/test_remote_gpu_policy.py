import os
import unittest
from unittest.mock import Mock,patch
from baseline import remote_coordinator,remote_submit,remote_worker

class RemoteGpuPolicyTest(unittest.TestCase):
    def test_unknown_remote_gpu_limit_denies_before_key_or_network(self):
        key=Mock(side_effect=AssertionError('key requested'))
        with patch.dict(os.environ,{'F03_ALLOW':'1','ALLOW_GPU':'1'}):
            with self.assertRaisesRegex(RuntimeError,'GPU-seconds limit'):
                remote_coordinator.run_task('access','A','/x','/y',None,None,key,lst_classpath='x',comment_id=1)
            key.assert_not_called()
            with self.assertRaisesRegex(RuntimeError,'GPU-seconds limit'):
                remote_submit.submit('access','A','/x',[],'/x',None,None,3,comment_id=1)
            opener=Mock(side_effect=AssertionError('network called'))
            with self.assertRaisesRegex(RuntimeError,'GPU-seconds limit'):
                remote_worker.exchange('access','A','/x','/x','/x',3,4,opener=opener)
            opener.assert_not_called()

if __name__=='__main__':unittest.main()
