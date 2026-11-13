import unittest
from unittest.mock import patch
from baseline import remote_readiness

class RemoteReadinessTest(unittest.TestCase):
    def test_live_capture_failure_cannot_authorize(self):
        with patch.object(remote_readiness,'capture',side_effect=ValueError('no review')):
            with self.assertRaises(ValueError):remote_readiness.inspect(1)
    def test_pass_is_observation_only(self):
        with patch.object(remote_readiness,'capture',return_value={'stage':'remote','snapshot':{}}) as capture:
            result=remote_readiness.inspect(7)
        capture.assert_called_once_with(7,stage='remote')
        self.assertFalse(result['guard_enabled']); self.assertFalse(result['request_authorized'])
        self.assertIsNone(result['remote_gpu_seconds']); self.assertFalse(result['billing_measured'])
    def test_wrong_stage_fails(self):
        with patch.object(remote_readiness,'capture',return_value={'stage':'runtime'}):
            with self.assertRaises(ValueError):remote_readiness.inspect(1)
