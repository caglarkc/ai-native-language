import unittest
from pathlib import Path
from unittest.mock import patch
import runtime_profile as p

class ProfileTests(unittest.TestCase):
    def test_lock(self):
        versions = p.pinned_versions(Path(__file__).with_name("requirements.lock"))
        self.assertEqual(len(versions), 64)
        self.assertEqual(versions["torch"], "2.8.0+cu128")
        self.assertEqual(versions["transformers"], "4.57.6")

    def test_bad_target_is_rejected(self):
        with patch.object(p.sys, "platform", "darwin"):
            with self.assertRaises(ValueError): p.target()

    def test_bad_lock_is_rejected(self):
        with patch.object(p, "LOCK_SHA256", "0" * 64):
            with self.assertRaises(ValueError):
                p.pinned_versions(Path(__file__).with_name("requirements.lock"))

if __name__ == "__main__": unittest.main()
