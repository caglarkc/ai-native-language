import errno
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import clone_staging as c


class CloneTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.base = self.root / 'base.gz'
        self.base.write_bytes(b'known base')
        self.sha = hashlib.sha256(b'known base').hexdigest()

    def fake_clone(self, source_fd, dirfd, name):
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=dirfd)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(os.pread(source_fd, 1000, 0))

    def test_clone_prefix_and_cleanup(self):
        with patch.object(c, '_is_apfs', return_value=True), patch.object(c, 'usage', return_value=10), patch.object(c, '_available', return_value=c.START_FREE + c.PHYSICAL_RESERVE), patch.object(c, '_clone_fd', side_effect=self.fake_clone):
            with c.staged_clone(self.base, self.root, b'overlay', self.sha) as clone:
                self.assertEqual(clone.read_bytes(), b'known baseoverlay')
                self.assertEqual(self.base.read_bytes(), b'known base')
                self.assertEqual(clone.parent.stat().st_mode & 0o777, 0o700)
                name = clone.parent
            self.assertFalse(name.exists())
            with self.assertRaises(RuntimeError):
                with c.staged_clone(self.base, self.root, b'overlay', self.sha):
                    raise RuntimeError('caller failed')
            self.assertEqual(list(self.root.iterdir()), [self.base])

    def test_fail_closed_and_cleanup(self):
        for error in (errno.ENOTSUP, errno.EEXIST):
            with self.subTest(error=error), patch.object(c, '_is_apfs', return_value=True), patch.object(c, 'usage', return_value=10), patch.object(c, '_available', return_value=c.START_FREE + c.PHYSICAL_RESERVE), patch.object(c, '_clone_fd', side_effect=OSError(error, 'failed')):
                with self.assertRaises(OSError):
                    with c.staged_clone(self.base, self.root, b'x', self.sha): pass
                self.assertEqual(list(self.root.iterdir()), [self.base])
        with patch.object(c, '_is_apfs', return_value=True), patch.object(c, 'usage', return_value=10), patch.object(c, '_available', side_effect=[c.START_FREE + c.PHYSICAL_RESERVE, c.START_FREE - 1]), patch.object(c, '_clone_fd', side_effect=self.fake_clone):
            with self.assertRaises(ValueError):
                with c.staged_clone(self.base, self.root, b'x', self.sha): pass
            self.assertEqual(list(self.root.iterdir()), [self.base])

    def test_preflight_limits(self):
        with self.assertRaises(ValueError):
            with c.staged_clone(self.base, self.root, b'x' * (c.MAX_OVERLAY + 1), self.sha): pass
        with patch.object(c, '_is_apfs', return_value=False), patch.object(c, '_clone_fd') as clone:
            with self.assertRaises(ValueError):
                with c.staged_clone(self.base, self.root, b'x', self.sha): pass
            clone.assert_not_called()
        with patch.object(c, '_is_apfs', return_value=True), patch.object(c, 'usage', return_value=c.CAP), patch.object(c, '_available', return_value=c.START_FREE + c.PHYSICAL_RESERVE), patch.object(c, '_clone_fd') as clone:
            with self.assertRaises(ValueError):
                with c.staged_clone(self.base, self.root, b'x', self.sha): pass
            clone.assert_not_called()

    def test_corrupt_clone_is_rejected(self):
        def wrong(source_fd, dirfd, name):
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=dirfd)
            with os.fdopen(fd, 'wb') as stream: stream.write(b'wrong base')
        with patch.object(c, '_is_apfs', return_value=True), patch.object(c, 'usage', return_value=10), patch.object(c, '_available', return_value=c.START_FREE + c.PHYSICAL_RESERVE), patch.object(c, '_clone_fd', side_effect=wrong):
            with self.assertRaises(ValueError):
                with c.staged_clone(self.base, self.root, b'x', self.sha): pass
            self.assertEqual(list(self.root.iterdir()), [self.base])
        with patch.object(c, '_is_apfs', return_value=True), patch.object(c, 'usage', return_value=0), patch.object(c, '_available', return_value=c.START_FREE + c.PHYSICAL_RESERVE - 1), patch.object(c, '_clone_fd') as clone:
            with self.assertRaises(ValueError):
                with c.staged_clone(self.base, self.root, b'x', self.sha): pass
            clone.assert_not_called()

    def test_source_growth_during_final_read_rejected_and_cleaned(self):
        original_hash = c._hash_fd
        source_inode = self.base.stat().st_ino
        calls = 0
        def grow_during_final_read(fd, count):
            nonlocal calls
            if os.fstat(fd).st_ino == source_inode:
                calls += 1
                if calls == 2:
                    with self.base.open('ab') as stream:
                        stream.write(b'growth')
            return original_hash(fd, count)
        with patch.object(c, '_is_apfs', return_value=True), patch.object(c, 'usage', return_value=10), patch.object(c, '_available', return_value=c.START_FREE + c.PHYSICAL_RESERVE), patch.object(c, '_clone_fd', side_effect=self.fake_clone), patch.object(c, '_hash_fd', side_effect=grow_during_final_read):
            with self.assertRaises(ValueError):
                with c.staged_clone(self.base, self.root, b'x', self.sha): pass
            self.assertEqual(self.base.read_bytes(), b'known basegrowth')
            self.assertEqual(list(self.root.iterdir()), [self.base])


if __name__ == '__main__': unittest.main()
