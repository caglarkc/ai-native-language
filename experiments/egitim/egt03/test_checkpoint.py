import tempfile
import unittest
from unittest.mock import patch
import os
from pathlib import Path
import checkpoint as c

class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root / "source"
        self.src.mkdir()
        for n in c.REQUIRED: (self.src / n).write_text(n)
        self.ident = {"run": "one", **{k: "a" * 64 for k in c.IDENTITY - {"run"}}}

    def test_publish_verify_and_immutable(self):
        dest = self.root / "checkpoint-1"
        c.publish(self.src, dest, self.ident)
        c.verify(dest, self.ident)
        with self.assertRaises(ValueError): c.publish(self.src, dest, self.ident)
        c.verify(dest, self.ident)

    def test_optional_profile_binds_checkpoint_and_rejects_cross_profile(self):
        alternate = {**self.ident, "profile":"b"*64}
        dest = self.root / "cp-profile"
        c.publish(self.src, dest, alternate)
        c.verify(dest, alternate)
        for identity in (self.ident, {**alternate, "profile":"c"*64}, {**alternate, "profile":"bad"}):
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                c.verify(dest, identity)
        old = self.root / "cp-legacy"
        c.publish(self.src, old, self.ident)
        with self.assertRaises(ValueError): c.verify(old, alternate)

    def test_corrupt_missing_extra_identity(self):
        dest = self.root / "checkpoint-1"
        c.publish(self.src, dest, self.ident)
        with self.assertRaises(ValueError): c.verify(dest, {**self.ident, "dataset": "b" * 64})
        (dest / "unexpected").touch()
        with self.assertRaises(ValueError): c.verify(dest, self.ident)
        (dest / "unexpected").unlink()
        (dest / "optimizer.pt").write_text("corrupt")
        with self.assertRaises(ValueError): c.verify(dest, self.ident)
        (dest / "optimizer.pt").unlink()
        with self.assertRaises(ValueError): c.verify(dest, self.ident)

    def test_incomplete_and_symlink(self):
        (self.src / "optimizer.pt").unlink()
        (self.src / "optimizer.pt").symlink_to(self.src / "scheduler.pt")
        with self.assertRaises(ValueError): c.publish(self.src, self.root / "cp", self.ident)
        self.assertFalse((self.root / "cp").exists())

    def test_interruption_preserves_old(self):
        old = self.root / "cp1"
        c.publish(self.src, old, self.ident)
        (self.src / "rng_state.pth").unlink()
        with self.assertRaises(ValueError): c.publish(self.src, self.root / "cp2", self.ident)
        c.verify(old, self.ident)
        self.assertFalse((self.root / "cp2").exists())

    def test_post_rename_verification_is_uncertain(self):
        dest = self.root / "cp1"
        with patch.object(c, "verify", side_effect=ValueError("post rename corruption")):
            with self.assertRaises(c.PublicationUncertain):
                c.publish(self.src, dest, self.ident)
        self.assertTrue(dest.exists())

    def test_marker_and_staging_rejected(self):
        dest = self.root / "cp1"
        c.publish(self.src, dest, self.ident)
        stage = self.root / ".checkpoint-stage-fake"
        os.rename(dest, stage)
        with self.assertRaises(ValueError): c.verify(stage, self.ident)
        os.rename(stage, dest)
        (dest / "COMMITTED").write_text("bad")
        with self.assertRaises(ValueError): c.verify(dest, self.ident)

    def test_failures_preserve_prior_and_signal_uncertain(self):
        old = self.root / "cp1"
        c.publish(self.src, old, self.ident)
        with patch.object(c.os, "fsync", side_effect=OSError("sync")):
            with self.assertRaises(OSError): c.publish(self.src, self.root / "cp2", self.ident)
        c.verify(old, self.ident)
        self.assertFalse((self.root / "cp2").exists())
        with patch.object(c.os, "rename", side_effect=OSError("rename")):
            with self.assertRaises(OSError): c.publish(self.src, self.root / "cp2", self.ident)
        c.verify(old, self.ident)
        self.assertFalse((self.root / "cp2").exists())
        real_fsync = os.fsync
        def fail_stage(fd):
            target = os.readlink("/proc/self/fd/" + str(fd))
            if Path(target).name.startswith(".checkpoint-stage-"):
                raise OSError("stage sync")
            return real_fsync(fd)
        with patch.object(c.os, "fsync", side_effect=fail_stage):
            with self.assertRaises(OSError):
                c.publish(self.src, self.root / "cp2", self.ident)
        c.verify(old, self.ident)
        self.assertFalse((self.root / "cp2").exists())
        def fail_parent(fd):
            if os.path.samefile("/proc/self/fd/" + str(fd), self.root):
                raise OSError("parent sync")
            return real_fsync(fd)
        with patch.object(c.os, "fsync", side_effect=fail_parent):
            with self.assertRaises(c.PublicationUncertain):
                c.publish(self.src, self.root / "cp2", self.ident)
        c.verify(old, self.ident)
        c.verify(self.root / "cp2", self.ident)

if __name__ == "__main__": unittest.main()
