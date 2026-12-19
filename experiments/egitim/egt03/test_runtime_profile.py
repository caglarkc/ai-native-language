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

    def test_exact_target(self):
        with patch.object(p.sys.implementation, "name", "cpython"), \
             patch.object(p.sys, "version_info", (3, 12, 16)), \
             patch.object(p.sys, "platform", "linux"), \
             patch.object(p.platform, "machine", return_value="x86_64"), \
             patch.object(p.platform, "libc_ver", return_value=("glibc", "2.35")):
            p.target()
            for version in ((3,12,13), (3,12,15), (3,13,0)):
                with patch.object(p.sys, "version_info", version), self.assertRaises(ValueError): p.target()
            with patch.object(p.sys.implementation, "name", "pypy"), self.assertRaises(ValueError): p.target()
            with patch.object(p.platform, "machine", return_value="aarch64"), self.assertRaises(ValueError): p.target()
            for libc in (("glibc", "2.27"), ("musl", "1.2")):
                with patch.object(p.platform, "libc_ver", return_value=libc), self.assertRaises(ValueError): p.target()

    def test_bad_lock_is_rejected(self):
        with patch.object(p, "LOCK_SHA256", "0" * 64):
            with self.assertRaises(ValueError):
                p.pinned_versions(Path(__file__).with_name("requirements.lock"))

if __name__ == "__main__": unittest.main()
