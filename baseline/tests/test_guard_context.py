from contextlib import nullcontext
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from baseline import guard_context as g, remote_capability as cap
from baseline.sandbox.guard import require_ready
from baseline.review_guard import require_reviewed

class GuardContextTest(unittest.TestCase):
    def test_no_environment_or_unreviewed_snapshot_opens_guards(self):
        with patch.dict(os.environ,{'F03_ALLOW':'1'}):
            with self.assertRaises(RuntimeError):require_ready()
            with self.assertRaises(RuntimeError):require_reviewed()
        with tempfile.TemporaryDirectory() as d, patch.object(cap,'ROOT',Path(d)/'auth'):
            cap.bootstrap()
            with patch('baseline.enablement_snapshot.capture',side_effect=ValueError('review missing')):
                with self.assertRaises(ValueError):
                    with g.coordinator(1): self.fail('not authorized')
            with self.assertRaises(RuntimeError):require_ready()
    def test_live_capture_scope_is_temporary(self):
        with tempfile.TemporaryDirectory() as d, patch.object(cap,'ROOT',Path(d)/'auth'):
            cap.bootstrap()
            with patch('baseline.enablement_snapshot.capture',return_value={'stage':'remote'}) as capture:
                with g.coordinator(17):require_ready();require_reviewed()
            capture.assert_called_once_with(17,stage='remote')
            with self.assertRaises(RuntimeError):require_ready()
    def test_invalid_worker_permit_does_not_open(self):
        r,w=os.pipe();os.write(w,b'fake');os.close(w)
        with patch('baseline.remote_worker._clean_head',return_value='a'*40),patch.object(cap,'consume',side_effect=ValueError('bad')):
            with self.assertRaises(ValueError):
                with g.worker(r,role='remote_model',task='access',arm='A',request_sha256='b'*64):self.fail('not authorized')
        with self.assertRaises(RuntimeError):require_ready()

if __name__=='__main__':unittest.main()

class RoleScopeTest(unittest.TestCase):
    def test_only_remote_or_coordinator_context_may_use_exception(self):
        for role in ('visible_test','oracle'):
            token=g._context.set(role)
            try:
                self.assertTrue(g.authorized());self.assertFalse(g.remote_model_authorized())
            finally:g._context.reset(token)
        for role in ('coordinator','remote_model'):
            token=g._context.set(role)
            try:self.assertTrue(g.remote_model_authorized())
            finally:g._context.reset(token)

class LocalStageContextTest(unittest.TestCase):
    def test_local_review_opens_local_guard_without_remote_exception(self):
        with tempfile.TemporaryDirectory() as d,patch.object(cap,'ROOT',Path(d)/'auth'):
            cap.bootstrap()
            with patch('baseline.enablement_snapshot.capture',return_value={'stage':'runtime'}) as capture:
                with g.coordinator(17,stage='runtime'):
                    require_ready();require_reviewed();self.assertFalse(g.remote_model_authorized())
            capture.assert_called_once_with(17,stage='runtime')
            with self.assertRaises(RuntimeError):require_ready()
